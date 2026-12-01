from datetime import date, time, timedelta
from io import StringIO
import secrets

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from unittest.mock import patch

from .constants import (
    METODO_PRESENCA_MANUAL,
    METODO_PRESENCA_QR,
    STATUS_PRESENCA_ATRASO,
    STATUS_PRESENCA_FALTA,
    STATUS_PRESENCA_PRESENTE,
)
from .services import gerar_token, hash_token
from .views import LOCALIZACAO_SESSAO
from .models import (
    Aluno,
    AlocacaoProfessor,
    Aula,
    Aviso,
    Cargo,
    Disciplina,
    Gestao,
    Matricula,
    PeriodoLetivo,
    Presenca,
    Professor,
    TentativaLogin,
    Turno,
    TokenChamada,
    Turma,
    Usuario,
)


class AutenticacaoTest(TestCase):
    def setUp(self):
        self.senha_teste = secrets.token_urlsafe(12)

    def test_telas_de_entrada_renderizam(self):
        for nome in ('splash', 'login', 'aluno_login', 'prof_login', 'cadastro'):
            with self.subTest(tela=nome):
                resposta = self.client.get(reverse(f'core:{nome}'))
                self.assertEqual(resposta.status_code, 200)

    def criar_aluno(self, ra, senha=None, status=True):
        auth_user = None
        if senha:
            auth_user = get_user_model().objects.create_user(username=ra, password=senha)
        usuario = Usuario.objects.create(
            auth_user=auth_user,
            nome='Aluno de Teste',
            email=f'{ra}@scope.test',
            senha_hash=auth_user.password if auth_user else '',
            telefone='0000000000',
            tipo_usuario='aluno',
            status=status,
        )
        aluno = Aluno.objects.create(
            usuario=usuario,
            ra=ra,
            cpf=f'9000000000{ra[-1]}',
            data_nascimento=date(2008, 1, 1),
            endereco='Endereço de teste',
        )
        return usuario, aluno, auth_user

    def test_cadastro_de_aluno_vincula_usuario_django_e_permite_login(self):
        ra = '12345678'
        usuario, _, _ = self.criar_aluno(ra)

        resposta = self.client.post(
            reverse('core:cadastro'),
            {'ra': ra, 'senha': self.senha_teste, 'confirmar': self.senha_teste},
        )

        self.assertRedirects(resposta, reverse('core:aluno_login'))
        usuario.refresh_from_db()
        self.assertIsNotNone(usuario.auth_user_id)
        self.assertNotEqual(usuario.senha_hash, self.senha_teste)
        self.assertTrue(usuario.auth_user.check_password(self.senha_teste))

        resposta = self.client.post(
            reverse('core:aluno_login'),
            {'ra': ra, 'senha': self.senha_teste},
        )
        self.assertRedirects(resposta, reverse('core:home'))
        self.assertEqual(TentativaLogin.objects.filter(sucesso=True).count(), 1)

    def test_cadastro_rejeita_ra_inexistente_com_mensagem_especifica(self):
        resposta = self.client.post(
            reverse('core:cadastro'),
            {'ra': '87654321', 'senha': 'senha123', 'confirmar': 'senha123'},
        )

        self.assertContains(resposta, 'RA não encontrado ou já cadastrado')
        self.assertFalse(get_user_model().objects.filter(username='87654321').exists())

    def test_login_bloqueia_usuario_scope_inativo_e_registra_tentativa(self):
        ra = '12345679'
        self.criar_aluno(ra, senha=self.senha_teste, status=False)

        resposta = self.client.post(
            reverse('core:aluno_login'),
            {'ra': ra, 'senha': self.senha_teste},
        )

        self.assertEqual(resposta.status_code, 200)
        tentativa = TentativaLogin.objects.get(identificador=ra)
        self.assertFalse(tentativa.sucesso)
        self.assertEqual(tentativa.usuario.email, f'{ra}@scope.test')

    def test_professor_e_gestao_entram_e_logout_exige_post(self):
        auth_user = get_user_model().objects.create_user(
            username='PROF-TESTE-01',
            email='professor@scope.test',
            password=self.senha_teste,
        )
        usuario = Usuario.objects.create(
            auth_user=auth_user,
            nome='Professora de Teste',
            email='professor@scope.test',
            senha_hash=auth_user.password,
            telefone='0000000000',
            tipo_usuario='professor',
            status=True,
        )
        Professor.objects.create(usuario=usuario, registro_funcional='PROF-TESTE-01')

        resposta = self.client.post(
            reverse('core:prof_login'),
            {'usuario': 'PROF-TESTE-01', 'senha': self.senha_teste},
        )
        self.assertRedirects(resposta, reverse('core:prof_home'))
        self.assertTrue(TentativaLogin.objects.get(identificador='PROF-TESTE-01').sucesso)

        self.assertEqual(self.client.get(reverse('core:sair')).status_code, 405)
        resposta = self.client.post(reverse('core:sair'))
        self.assertRedirects(resposta, reverse('core:login'))

        cargo = Cargo.objects.create(nome_cargo='Coordenação', setor='Gestão')
        gestao_auth = get_user_model().objects.create_user(
            username='GESTAO-TESTE-01',
            email='gestao@scope.test',
            password=self.senha_teste,
        )
        gestao_usuario = Usuario.objects.create(
            auth_user=gestao_auth,
            nome='Gestora de Teste',
            email='gestao@scope.test',
            senha_hash=gestao_auth.password,
            telefone='0000000000',
            tipo_usuario='gestao',
            status=True,
        )
        Gestao.objects.create(usuario=gestao_usuario, cargo=cargo)
        resposta = self.client.post(
            reverse('core:prof_login'),
            {'usuario': 'gestao@scope.test', 'senha': self.senha_teste},
        )
        self.assertRedirects(resposta, reverse('core:prof_home'))
        self.assertTrue(TentativaLogin.objects.get(identificador='gestao@scope.test').sucesso)

    def test_seed_demo_cria_contas_e_nao_duplica_registros(self):
        saida = StringIO()
        call_command('seed_demo', stdout=saida)
        call_command('seed_demo', stdout=StringIO())

        self.assertEqual(Usuario.objects.count(), 5)
        self.assertEqual(Aluno.objects.count(), 3)
        self.assertEqual(Matricula.objects.count(), 3)
        self.assertEqual(get_user_model().objects.count(), 2)
        self.assertEqual(Aula.objects.count(), 20)
        self.assertEqual(Presenca.objects.count(), 20)
        self.assertEqual(Aviso.objects.count(), 3)
        self.assertEqual(Presenca.objects.filter(status=STATUS_PRESENCA_PRESENTE).count(), 14)
        self.assertEqual(Presenca.objects.filter(status=STATUS_PRESENCA_FALTA).count(), 3)
        self.assertEqual(Presenca.objects.filter(status=STATUS_PRESENCA_ATRASO).count(), 3)
        self.assertRegex(saida.getvalue(), r'Professor: registro PROF-DEMO-001 \| e-mail .* \| senha .+')


class TelasAlunoTest(TestCase):
    def setUp(self):
        self.auth_user = get_user_model().objects.create_user(
            username='aluno-telas',
            password=secrets.token_urlsafe(12),
        )
        self.usuario = Usuario.objects.create(
            auth_user=self.auth_user,
            nome='Ana Exemplo',
            email='ana.telas@scope.test',
            senha_hash=self.auth_user.password,
            telefone='0000000000',
            tipo_usuario='aluno',
            status=True,
        )
        self.aluno = Aluno.objects.create(
            usuario=self.usuario,
            ra='300000000099',
            cpf='90000000099',
            data_nascimento=date(2008, 1, 1),
            endereco='Endereço de teste',
        )
        turno = Turno.objects.create(
            nome='Turno de teste',
            horario_inicio='08:00',
            horario_fim='12:00',
        )
        turma = Turma.objects.create(
            turno=turno,
            nome='Turma de teste',
            ano_letivo=timezone.localdate().year,
            capacidade=30,
            status='ativa',
        )
        periodo = PeriodoLetivo.objects.create(
            nome='Período de teste',
            ano_letivo=timezone.localdate().year,
            data_inicio=date(timezone.localdate().year, 1, 1),
            data_fim=date(timezone.localdate().year, 12, 31),
            status='ativo',
        )
        professor_usuario = Usuario.objects.create(
            nome='Professor de Teste',
            email='prof.telas@scope.test',
            senha_hash='',
            telefone='0000000000',
            tipo_usuario='professor',
            status=True,
        )
        professor = Professor.objects.create(
            usuario=professor_usuario,
            registro_funcional='PROF-TELAS',
        )
        self.disciplinas = [
            Disciplina.objects.create(nome='Matemática', carga_horaria=60),
            Disciplina.objects.create(nome='Português', carga_horaria=60),
        ]
        self.alocacoes = [
            AlocacaoProfessor.objects.create(
                professor=professor,
                turma=turma,
                disciplina=disciplina,
                periodo=periodo,
            )
            for disciplina in self.disciplinas
        ]
        self.client.force_login(self.auth_user)

    def criar_presenca(self, indice, status, disciplina_indice):
        data_aula = timezone.localdate()
        aula = Aula.objects.create(
            alocacao=self.alocacoes[disciplina_indice],
            data_aula=data_aula,
            hora_inicio=time(8 + indice, 0),
            hora_fim=time(8 + indice, 50),
            conteudo='Aula de teste',
        )
        Presenca.objects.create(
            aula=aula,
            aluno=self.aluno,
            status=status,
            registrada_em=timezone.now(),
            metodo=METODO_PRESENCA_QR,
        )

    def test_acesso_sem_login_redireciona(self):
        self.client.logout()
        resposta = self.client.get(reverse('core:freq'))
        self.assertEqual(resposta.status_code, 302)
        self.assertTrue(resposta.url.startswith(reverse('core:login')))

    def test_home_mostra_primeiro_nome_e_atalhos(self):
        resposta = self.client.get(reverse('core:home'))
        self.assertContains(resposta, 'Olá, Ana')
        for nome in ('loc', 'chat', 'freq', 'qr', 'avisos'):
            self.assertContains(resposta, reverse(f'core:{nome}'))

    def test_configuracoes_e_paginas_institucionais_renderizam_com_volta_ao_perfil(self):
        config = self.client.get(reverse('core:config'))
        self.assertContains(config, 'Ana Exemplo')
        self.assertContains(config, 'RA: 300000000099')
        for nome in ('sobre', 'politica', 'termo'):
            with self.subTest(pagina=nome):
                resposta = self.client.get(reverse(f'core:{nome}'))
                self.assertEqual(resposta.status_code, 200)
                self.assertContains(resposta, reverse('core:home'))

    def test_frequencia_geral_e_por_disciplina_e_totais_do_mes(self):
        self.criar_presenca(0, STATUS_PRESENCA_PRESENTE, 0)
        self.criar_presenca(1, STATUS_PRESENCA_ATRASO, 1)
        self.criar_presenca(2, STATUS_PRESENCA_FALTA, 0)
        self.criar_presenca(3, STATUS_PRESENCA_PRESENTE, 1)

        resposta = self.client.get(reverse('core:freq'))
        self.assertContains(resposta, '75%')
        self.assertContains(resposta, '50%')
        self.assertContains(resposta, '100%')
        self.assertContains(resposta, '2</b>presenças')
        self.assertContains(resposta, '1</b>faltas')
        self.assertContains(resposta, '1</b>atrasos')

    def test_frequencia_vazia_mostra_zero_e_aviso(self):
        resposta = self.client.get(reverse('core:freq'))
        self.assertContains(resposta, '0%')
        self.assertContains(resposta, 'Ainda não há registros de presença')

    def test_localizacao_invalida_e_rejeitada(self):
        resposta = self.client.post(
            reverse('core:loc'),
            {'lat': '90.01', 'lon': '0'},
        )
        self.assertEqual(resposta.status_code, 400)
        self.assertNotIn('scope_localizacao_confirmada', self.client.session)

    def test_chat_api_responde_frequencia_e_resposta_padrao(self):
        self.criar_presenca(0, STATUS_PRESENCA_PRESENTE, 0)
        self.criar_presenca(1, STATUS_PRESENCA_FALTA, 1)

        frequencia = self.client.post(
            reverse('core:chat_api'),
            data='{"q": "Qual minha frequência?"}',
            content_type='application/json',
        )
        self.assertEqual(frequencia.status_code, 200)
        self.assertIn('50%', frequencia.json()['resposta'])

        padrao = self.client.post(
            reverse('core:chat_api'),
            data='{"q": "olá"}',
            content_type='application/json',
        )
        self.assertEqual(
            padrao.json()['resposta'],
            'Posso ajudar com frequência, avisos e localização. Sobre qual assunto?',
        )


class ChamadaPresencaTest(TestCase):
    def setUp(self):
        self.agora = timezone.now()
        self.prof_auth = get_user_model().objects.create_user(
            username='prof-chamada',
            password=secrets.token_urlsafe(12),
        )
        self.prof_usuario = Usuario.objects.create(
            auth_user=self.prof_auth,
            nome='Professor Chamada',
            email='prof.chamada@scope.test',
            senha_hash=self.prof_auth.password,
            telefone='0000000000',
            tipo_usuario='professor',
            status=True,
        )
        self.professor = Professor.objects.create(
            usuario=self.prof_usuario,
            registro_funcional='PROF-CHAMADA',
        )
        self.turno = Turno.objects.create(
            nome='Manhã Chamada',
            horario_inicio=time(8, 0),
            horario_fim=time(12, 0),
        )
        self.turma = Turma.objects.create(
            turno=self.turno,
            nome='3ºD Chamada',
            ano_letivo=timezone.localdate().year,
            capacidade=30,
            status='ativa',
        )
        self.periodo = PeriodoLetivo.objects.create(
            nome='Período Chamada',
            ano_letivo=timezone.localdate().year,
            data_inicio=date(timezone.localdate().year, 1, 1),
            data_fim=date(timezone.localdate().year, 12, 31),
            status='ativo',
        )
        self.disciplina = Disciplina.objects.create(
            nome='Ciências Chamada',
            carga_horaria=60,
        )
        self.alocacao = AlocacaoProfessor.objects.create(
            professor=self.professor,
            turma=self.turma,
            disciplina=self.disciplina,
            periodo=self.periodo,
        )
        self.auth_aluno = get_user_model().objects.create_user(
            username='aluno-chamada',
            password=secrets.token_urlsafe(12),
        )
        self.usuario_aluno = Usuario.objects.create(
            auth_user=self.auth_aluno,
            nome='Ána de Teste',
            email='ana.chamada@scope.test',
            senha_hash=self.auth_aluno.password,
            telefone='0000000000',
            tipo_usuario='aluno',
            status=True,
        )
        self.aluno = Aluno.objects.create(
            usuario=self.usuario_aluno,
            ra='300000000099',
            cpf='90000000099',
            data_nascimento=date(2008, 1, 1),
            endereco='Endereço de teste',
        )
        self.matricular(self.aluno, self.turma)
        self.aula = self.criar_aula()
        self.chamada, self.token = self.criar_chamada(self.aula, self.agora)
        self.client.force_login(self.auth_aluno)

    def matricular(self, aluno, turma):
        return Matricula.objects.create(
            aluno=aluno,
            turma=turma,
            data_matricula=timezone.localdate(),
            status='ativa',
        )

    def criar_aula(self, alocacao=None, latitude=0.0, longitude=0.0, raio=150):
        return Aula.objects.create(
            alocacao=alocacao or self.alocacao,
            data_aula=timezone.localdate(),
            hora_inicio=time(8, 0),
            hora_fim=time(8, 50),
            conteudo='Aula de chamada',
            latitude=latitude,
            longitude=longitude,
            raio_metros=raio,
        )

    def criar_chamada(self, aula, gerado_em, ativo=True, professor=None):
        token = gerar_token(aula.pk, gerado_em)
        chamada = TokenChamada.objects.create(
            aula=aula,
            professor=professor or self.professor,
            token_hash=hash_token(token),
            gerado_em=gerado_em,
            expira_em=gerado_em + timedelta(minutes=50),
            ativo=ativo,
        )
        return chamada, token

    def confirmar_localizacao(self, latitude=0, longitude=0, confirmada_em=None):
        sessao = self.client.session
        sessao[LOCALIZACAO_SESSAO] = {
            'latitude': str(latitude),
            'longitude': str(longitude),
            'confirmada_em': (confirmada_em or self.agora).isoformat(),
        }
        sessao.save()

    def postar_token(self, token=None, nome='Ana de Teste'):
        return self.client.post(
            reverse('core:token'),
            {'nome': nome, 'token': token or self.token},
        )

    def test_token_correto_registra_presenca_e_hash_nao_e_token_em_texto(self):
        self.confirmar_localizacao()
        resposta = self.postar_token(nome='ÁNA DE TESTE')

        self.assertRedirects(resposta, reverse('core:presenca_ok'))
        presenca = Presenca.objects.get(aula=self.aula, aluno=self.aluno)
        self.assertEqual(presenca.status, STATUS_PRESENCA_PRESENTE)
        self.assertEqual(presenca.metodo, METODO_PRESENCA_QR)
        self.assertEqual((presenca.latitude, presenca.longitude), (0.0, 0.0))
        self.assertEqual(len(self.chamada.token_hash), 64)
        self.assertNotEqual(self.chamada.token_hash, self.token)

    def test_token_errado_e_rejeitado(self):
        resposta = self.postar_token(token='000000')
        self.assertContains(resposta, 'Token inválido, expirado')
        self.assertFalse(Presenca.objects.filter(aula=self.aula, aluno=self.aluno).exists())

    def test_token_expirado_e_rejeitado(self):
        chamada, token = self.criar_chamada(
            self.aula,
            self.agora - timedelta(minutes=51),
        )
        resposta = self.postar_token(token=token)
        self.assertContains(resposta, 'Token inválido, expirado')
        self.assertFalse(Presenca.objects.filter(aula=self.aula, aluno=self.aluno).exists())
        chamada.delete()

    def test_aluno_matriculado_em_outra_turma_nao_usa_token(self):
        outra_turma = Turma.objects.create(
            turno=self.turno,
            nome='Outra turma',
            ano_letivo=timezone.localdate().year,
            capacidade=30,
            status='ativa',
        )
        outra_alocacao = AlocacaoProfessor.objects.create(
            professor=self.professor,
            turma=outra_turma,
            disciplina=self.disciplina,
            periodo=self.periodo,
        )
        outra_aula = self.criar_aula(alocacao=outra_alocacao)
        _, token_outra_turma = self.criar_chamada(outra_aula, self.agora)

        resposta = self.postar_token(token=token_outra_turma)
        self.assertContains(resposta, 'Token inválido, expirado')
        self.assertFalse(Presenca.objects.filter(aula=outra_aula, aluno=self.aluno).exists())

    def test_localizacao_ausente_antiga_e_fora_do_raio_sao_rejeitadas(self):
        sem_localizacao = self.postar_token()
        self.assertContains(sem_localizacao, 'Confirme sua localização')

        self.confirmar_localizacao(confirmada_em=self.agora - timedelta(minutes=31))
        localizacao_antiga = self.postar_token()
        self.assertContains(localizacao_antiga, 'Confirme sua localização')

        self.confirmar_localizacao(latitude=0, longitude=0.01)
        fora_do_raio = self.postar_token()
        self.assertContains(fora_do_raio, 'fora do raio permitido')
        self.assertFalse(Presenca.objects.filter(aula=self.aula, aluno=self.aluno).exists())

    def test_presenca_duplicada_e_bloqueada(self):
        self.confirmar_localizacao()
        primeira = self.postar_token()
        segunda = self.postar_token()

        self.assertRedirects(primeira, reverse('core:presenca_ok'))
        self.assertContains(segunda, 'já foi registrada')
        self.assertEqual(Presenca.objects.filter(aula=self.aula, aluno=self.aluno).count(), 1)

    def test_registro_apos_15_minutos_fica_como_atraso(self):
        gerado_em = self.agora - timedelta(minutes=15, seconds=1)
        chamada, token = self.criar_chamada(self.aula, gerado_em)
        self.confirmar_localizacao()

        with patch('scope.views.timezone.now', return_value=self.agora):
            resposta = self.postar_token(token=token)

        self.assertRedirects(resposta, reverse('core:presenca_ok'))
        self.assertEqual(
            Presenca.objects.get(aula=self.aula, aluno=self.aluno).status,
            STATUS_PRESENCA_ATRASO,
        )
        chamada.delete()

    def test_encerrar_aula_cria_faltas_para_quem_nao_registrou(self):
        self.client.force_login(self.prof_auth)
        outro_auth = get_user_model().objects.create_user(
            username='outro-aluno',
            password=secrets.token_urlsafe(12),
        )
        outro_usuario = Usuario.objects.create(
            auth_user=outro_auth,
            nome='Outro Aluno',
            email='outro.aluno@scope.test',
            senha_hash=outro_auth.password,
            telefone='0000000000',
            tipo_usuario='aluno',
            status=True,
        )
        outro_aluno = Aluno.objects.create(
            usuario=outro_usuario,
            ra='300000000098',
            cpf='90000000098',
            data_nascimento=date(2008, 1, 2),
            endereco='Endereço de teste',
        )
        self.matricular(outro_aluno, self.turma)
        Presenca.objects.create(
            aula=self.aula,
            aluno=self.aluno,
            status=STATUS_PRESENCA_PRESENTE,
            registrada_em=self.agora,
            metodo=METODO_PRESENCA_QR,
        )

        resposta = self.client.post(
            reverse('core:aula_encerrar', args=[self.aula.pk])
        )

        self.assertRedirects(resposta, reverse('core:lista', args=[self.turma.pk]))
        self.chamada.refresh_from_db()
        self.assertFalse(self.chamada.ativo)
        falta = Presenca.objects.get(aula=self.aula, aluno=outro_aluno)
        self.assertEqual(falta.status, STATUS_PRESENCA_FALTA)
        self.assertEqual(falta.metodo, METODO_PRESENCA_MANUAL)

    def test_perfis_nao_acessam_telas_do_outro_papel(self):
        aluno_em_tela_professor = self.client.get(reverse('core:turmas'))
        self.assertEqual(aluno_em_tela_professor.status_code, 302)

        self.client.force_login(self.prof_auth)
        professor_em_tela_aluno = self.client.get(reverse('core:freq'))
        self.assertEqual(professor_em_tela_aluno.status_code, 302)
