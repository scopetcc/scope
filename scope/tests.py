from datetime import date, time, timedelta
from decimal import Decimal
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
    Avaliacao,
    Aula,
    Aviso,
    Cargo,
    Disciplina,
    Gestao,
    Matricula,
    Nota,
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

        with self.assertLogs('scope.views', level='INFO') as logs:
            resposta = self.client.post(
                reverse('core:aluno_login'),
                {'ra': ra, 'senha': self.senha_teste},
            )

        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, 'RA ou senha inválidos, ou conta inativa.')
        self.assertTrue(any('status inativo' in linha for linha in logs.output))
        self.assertNotIn(self.senha_teste, '\n'.join(logs.output))
        tentativa = TentativaLogin.objects.get(identificador=ra)
        self.assertFalse(tentativa.sucesso)
        self.assertEqual(tentativa.usuario.email, f'{ra}@scope.test')

    def test_login_registra_username_de_aluno_divergente_do_ra(self):
        auth_user = get_user_model().objects.create_user(
            username='12345678',
            password=self.senha_teste,
        )
        usuario = Usuario.objects.create(
            auth_user=auth_user,
            nome='Aluno de Teste',
            email='98765432@scope.test',
            senha_hash=auth_user.password,
            telefone='0000000000',
            tipo_usuario='aluno',
            status=True,
        )
        Aluno.objects.create(
            usuario=usuario,
            ra='98765432',
            cpf='90000000098',
            data_nascimento=date(2008, 1, 1),
            endereco='Endereço de teste',
        )

        with self.assertLogs('scope.views', level='INFO') as logs:
            resposta = self.client.post(
                reverse('core:aluno_login'),
                {'ra': '98765432', 'senha': self.senha_teste},
            )

        self.assertEqual(resposta.status_code, 200)
        self.assertTrue(
            any('username do User diferente do RA' in linha for linha in logs.output)
        )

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

        aluno_demo = Aluno.objects.get(cpf='90000000001')
        aluno_demo.ra = '999999999999'
        aluno_demo.save(update_fields=['ra'])
        aluno_demo.usuario.nome = 'Nome antigo'
        aluno_demo.usuario.email = 'email.antigo@scope.test'
        aluno_demo.usuario.save(update_fields=['nome', 'email'])
        aluno_demo.usuario.auth_user.set_password('SenhaPersonalizada123!')
        aluno_demo.usuario.auth_user.save(update_fields=['password'])
        professor_demo = Professor.objects.get(registro_funcional='PROF-DEMO-001')
        professor_demo.usuario.auth_user.set_password('SenhaProfessor456!')
        professor_demo.usuario.auth_user.save(update_fields=['password'])

        call_command('seed_demo', stdout=StringIO())

        self.assertEqual(Usuario.objects.count(), 5)
        self.assertEqual(Aluno.objects.count(), 3)
        self.assertEqual(Matricula.objects.count(), 3)
        self.assertEqual(Turno.objects.count(), 1)
        self.assertEqual(Turma.objects.count(), 1)
        self.assertEqual(PeriodoLetivo.objects.count(), 1)
        self.assertEqual(Disciplina.objects.count(), 2)
        self.assertEqual(AlocacaoProfessor.objects.count(), 2)
        self.assertEqual(get_user_model().objects.count(), 2)
        self.assertEqual(Aula.objects.count(), 20)
        self.assertEqual(Presenca.objects.count(), 20)
        self.assertEqual(Aviso.objects.count(), 3)
        self.assertEqual(Presenca.objects.filter(status=STATUS_PRESENCA_PRESENTE).count(), 14)
        self.assertEqual(Presenca.objects.filter(status=STATUS_PRESENCA_FALTA).count(), 3)
        self.assertEqual(Presenca.objects.filter(status=STATUS_PRESENCA_ATRASO).count(), 3)
        aluno_demo.refresh_from_db()
        aluno_demo.usuario.refresh_from_db()
        aluno_demo.usuario.auth_user.refresh_from_db()
        self.assertEqual(aluno_demo.ra, '00001117551027')
        self.assertEqual(aluno_demo.usuario.nome, 'Caio')
        self.assertEqual(
            aluno_demo.usuario.email,
            '00001117551027sp@al.educacao.sp.gov.br',
        )
        self.assertTrue(
            aluno_demo.usuario.auth_user.check_password('SenhaPersonalizada123!')
        )
        self.assertEqual(aluno_demo.usuario.auth_user.username, aluno_demo.ra)
        resposta = self.client.post(
            reverse('core:aluno_login'),
            {'ra': aluno_demo.ra, 'senha': 'SenhaPersonalizada123!'},
        )
        self.assertRedirects(resposta, reverse('core:home'))
        diagnostico = StringIO()
        call_command(
            'diagnostico_login',
            aluno_demo.ra,
            '--senha',
            'SenhaPersonalizada123!',
            stdout=diagnostico,
        )
        self.assertIn('User.username: 00001117551027', diagnostico.getvalue())
        self.assertIn('Senha informada válida: sim', diagnostico.getvalue())
        self.assertNotIn(aluno_demo.usuario.auth_user.password, diagnostico.getvalue())
        self.assertTrue(
            professor_demo.usuario.auth_user.check_password('SenhaProfessor456!')
        )
        self.assertIn('Professor | PROF-DEMO-001 | ScopeDemo123!', saida.getvalue())
        self.assertIn(
            'Aluno | 00001117551027 | AlunoDemo123!',
            saida.getvalue(),
        )
        professor = Professor.objects.get(registro_funcional='PROF-DEMO-001')
        turma = Turma.objects.get(nome='3ºD', ano_letivo=timezone.localdate().year)
        self.assertEqual(
            AlocacaoProfessor.objects.filter(professor=professor, turma=turma).count(),
            2,
        )
        self.assertEqual(Matricula.objects.filter(turma=turma).count(), 3)

        aluno_demo.usuario.auth_user.set_password('SenhaManual789!')
        aluno_demo.usuario.auth_user.is_active = False
        aluno_demo.usuario.auth_user.save(update_fields=['password', 'is_active'])
        aluno_demo.usuario.status = False
        aluno_demo.usuario.tipo_usuario = 'gestao'
        aluno_demo.usuario.save(update_fields=['status', 'tipo_usuario'])
        professor_demo.usuario.auth_user.set_password('SenhaProfessor789!')
        professor_demo.usuario.auth_user.is_active = False
        professor_demo.usuario.auth_user.save(update_fields=['password', 'is_active'])
        professor_demo.usuario.status = False
        professor_demo.usuario.tipo_usuario = 'aluno'
        professor_demo.usuario.save(update_fields=['status', 'tipo_usuario'])

        call_command('seed_demo', '--reset-senhas', stdout=StringIO())

        aluno_demo.refresh_from_db()
        aluno_demo.usuario.refresh_from_db()
        aluno_demo.usuario.auth_user.refresh_from_db()
        professor_demo.usuario.refresh_from_db()
        professor_demo.usuario.auth_user.refresh_from_db()
        self.assertTrue(aluno_demo.usuario.auth_user.check_password('AlunoDemo123!'))
        self.assertTrue(aluno_demo.usuario.auth_user.is_active)
        self.assertTrue(aluno_demo.usuario.status)
        self.assertEqual(aluno_demo.usuario.tipo_usuario, 'aluno')
        self.assertIsNotNone(aluno_demo.usuario.auth_user_id)
        self.assertTrue(
            professor_demo.usuario.auth_user.check_password('ScopeDemo123!')
        )
        self.assertTrue(professor_demo.usuario.auth_user.is_active)
        self.assertTrue(professor_demo.usuario.status)
        self.assertEqual(professor_demo.usuario.tipo_usuario, 'professor')
        self.assertIsNotNone(professor_demo.usuario.auth_user_id)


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

    def test_lista_aceita_turmas_parecidas_com_multiplas_alocacoes(self):
        turma_parecida = Turma.objects.create(
            turno=self.turno,
            nome=self.turma.nome,
            ano_letivo=self.turma.ano_letivo,
            capacidade=30,
            status='ativa',
        )
        outra_disciplina = Disciplina.objects.create(
            nome='Biologia Chamada',
            carga_horaria=60,
        )
        AlocacaoProfessor.objects.create(
            professor=self.professor,
            turma=self.turma,
            disciplina=outra_disciplina,
            periodo=self.periodo,
        )
        AlocacaoProfessor.objects.create(
            professor=self.professor,
            turma=turma_parecida,
            disciplina=outra_disciplina,
            periodo=self.periodo,
        )
        self.client.force_login(self.prof_auth)

        resposta = self.client.get(
            reverse('core:lista', args=[self.turma.pk])
        )

        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.context['turma'].pk, self.turma.pk)

    def test_aula_nova_escolhe_alocacao_deterministica_entre_periodos(self):
        outro_periodo = PeriodoLetivo.objects.create(
            nome='Período posterior',
            ano_letivo=self.periodo.ano_letivo,
            data_inicio=self.periodo.data_inicio + timedelta(days=1),
            data_fim=self.periodo.data_fim,
            status='ativo',
        )
        AlocacaoProfessor.objects.create(
            professor=self.professor,
            turma=self.turma,
            disciplina=self.disciplina,
            periodo=outro_periodo,
        )
        self.client.force_login(self.prof_auth)

        resposta = self.client.post(
            reverse('core:aula_nova', args=[self.turma.pk]),
            {'disciplina': self.disciplina.pk, 'raio_metros': '150'},
        )

        self.assertEqual(resposta.status_code, 302)
        aula_criada = Aula.objects.exclude(pk=self.aula.pk).get()
        self.assertEqual(aula_criada.alocacao.periodo_id, outro_periodo.pk)

    def test_dedup_turmas_lista_sem_alterar_e_mescla_com_apply(self):
        duplicada = Turma.objects.create(
            turno=self.turno,
            nome=self.turma.nome,
            ano_letivo=self.turma.ano_letivo,
            capacidade=30,
            status='ativa',
        )
        matricula_conflitante = self.matricular(self.aluno, duplicada)

        outro_usuario = Usuario.objects.create(
            nome='Aluno adicional',
            email='aluno.adicional@scope.test',
            senha_hash='',
            telefone='0000000000',
            tipo_usuario='aluno',
            status=True,
        )
        outro_aluno = Aluno.objects.create(
            usuario=outro_usuario,
            ra='400000000099',
            cpf='80000000099',
            data_nascimento=date(2008, 1, 2),
            endereco='Endereço de teste',
        )
        matricula_movel = self.matricular(outro_aluno, duplicada)

        alocacao_duplicada = AlocacaoProfessor.objects.create(
            professor=self.professor,
            turma=duplicada,
            disciplina=self.disciplina,
            periodo=self.periodo,
        )
        aula_movel = Aula.objects.create(
            alocacao=alocacao_duplicada,
            data_aula=timezone.localdate() - timedelta(days=1),
            hora_inicio=time(9, 0),
            hora_fim=time(9, 50),
            conteudo='Aula que deve ser preservada',
        )
        avaliacao_movel = Avaliacao.objects.create(
            alocacao=alocacao_duplicada,
            periodo=self.periodo,
            titulo='Avaliação preservada',
            tipo='prova',
            valor_maximo=Decimal('10.00'),
            data_avaliacao=timezone.localdate(),
        )
        nota = Nota.objects.create(
            avaliacao=avaliacao_movel,
            aluno=outro_aluno,
            nota=Decimal('9.00'),
            lancada_em=self.agora,
        )

        saida = StringIO()
        call_command('dedup_turmas', stdout=saida)

        self.assertTrue(Turma.objects.filter(pk=duplicada.pk).exists())
        self.assertTrue(Matricula.objects.filter(pk=matricula_movel.pk).exists())
        self.assertTrue(AlocacaoProfessor.objects.filter(pk=alocacao_duplicada.pk).exists())
        self.assertIn(str(duplicada.pk), saida.getvalue())

        call_command('dedup_turmas', apply=True, stdout=StringIO())

        self.assertFalse(Turma.objects.filter(pk=duplicada.pk).exists())
        self.assertFalse(Matricula.objects.filter(pk=matricula_conflitante.pk).exists())
        self.assertEqual(
            Matricula.objects.filter(aluno=self.aluno, turma=self.turma).count(),
            1,
        )
        self.assertTrue(Matricula.objects.filter(pk=matricula_movel.pk, turma=self.turma).exists())
        self.assertEqual(
            AlocacaoProfessor.objects.filter(
                turma=self.turma,
                professor=self.professor,
                disciplina=self.disciplina,
                periodo=self.periodo,
            ).count(),
            1,
        )
        aula_movel.refresh_from_db()
        avaliacao_movel.refresh_from_db()
        self.assertEqual(aula_movel.alocacao_id, self.alocacao.pk)
        self.assertEqual(avaliacao_movel.alocacao_id, self.alocacao.pk)
        self.assertTrue(Nota.objects.filter(pk=nota.pk).exists())

    def test_home_professor_mostra_dados_e_aula_aberta(self):
        self.client.force_login(self.prof_auth)

        resposta = self.client.get(reverse('core:prof_home'))

        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, self.prof_usuario.nome)
        self.assertContains(resposta, self.professor.registro_funcional)
        self.assertEqual(resposta.context['total_turmas'], 1)
        self.assertEqual(resposta.context['aulas_abertas_hoje'], 1)
        self.assertEqual(resposta.context['aula_aberta'].aula_id, self.aula.pk)
        self.assertContains(resposta, 'Continuar aula')
        self.assertContains(resposta, 'Frequência dos alunos')
        self.assertNotContains(resposta, 'Chat')

    def test_aula_nova_salva_localizacao_e_raio(self):
        self.client.force_login(self.prof_auth)

        resposta = self.client.post(
            reverse('core:aula_nova', args=[self.turma.pk]),
            {
                'disciplina': self.disciplina.pk,
                'latitude': '-23.55',
                'longitude': '-46.63',
                'raio_metros': '220',
            },
        )

        aula = Aula.objects.exclude(pk=self.aula.pk).get()
        self.assertRedirects(
            resposta,
            reverse('core:aula_qr', args=[aula.pk]),
        )
        self.assertEqual(aula.latitude, -23.55)
        self.assertEqual(aula.longitude, -46.63)
        self.assertEqual(aula.raio_metros, 220)

    def test_aula_nova_opcoes_enviam_pk_da_disciplina(self):
        self.client.force_login(self.prof_auth)

        resposta = self.client.get(
            reverse('core:aula_nova', args=[self.turma.pk])
        )

        self.assertEqual(resposta.status_code, 200)
        self.assertIn(
            f'<option value="{self.disciplina.pk}"',
            resposta.content.decode(),
        )

    def test_aula_nova_sem_localizacao_usa_raio_padrao_e_avisa_no_qr(self):
        self.client.force_login(self.prof_auth)
        tela = self.client.get(reverse('core:aula_nova', args=[self.turma.pk]))
        self.assertEqual(tela.context['form']['raio_metros'].value(), 150)

        resposta = self.client.post(
            reverse('core:aula_nova', args=[self.turma.pk]),
            {'disciplina': self.disciplina.pk, 'raio_metros': '150'},
        )

        aula = Aula.objects.exclude(pk=self.aula.pk).get()
        self.assertRedirects(
            resposta,
            reverse('core:aula_qr', args=[aula.pk]),
        )
        self.assertIsNone(aula.latitude)
        self.assertIsNone(aula.longitude)
        self.assertEqual(aula.raio_metros, 150)
        self.assertContains(
            self.client.get(reverse('core:aula_qr', args=[aula.pk])),
            'a distância do aluno não será conferida',
        )

    def test_aula_nova_rejeita_localizacao_invalida(self):
        self.client.force_login(self.prof_auth)
        total_aulas = Aula.objects.count()

        resposta = self.client.post(
            reverse('core:aula_nova', args=[self.turma.pk]),
            {
                'disciplina': self.disciplina.pk,
                'latitude': '91',
                'longitude': '0',
                'raio_metros': '150',
            },
        )

        self.assertEqual(resposta.status_code, 200)
        self.assertIn('latitude', resposta.context['form'].errors)
        self.assertContains(
            resposta,
            f'value="{self.disciplina.pk}" selected',
        )
        self.assertEqual(Aula.objects.count(), total_aulas)

    def test_aula_nova_rejeita_disciplina_nao_alocada_ao_professor(self):
        self.client.force_login(self.prof_auth)
        disciplina_alheia = Disciplina.objects.create(
            nome='Disciplina não alocada',
            carga_horaria=60,
        )
        total_aulas = Aula.objects.count()

        resposta = self.client.post(
            reverse('core:aula_nova', args=[self.turma.pk]),
            {'disciplina': disciplina_alheia.pk, 'raio_metros': '150'},
        )

        self.assertEqual(resposta.status_code, 200)
        self.assertIn('disciplina', resposta.context['form'].errors)
        self.assertEqual(Aula.objects.count(), total_aulas)

    def test_marcacao_manual_cria_e_atualiza_presenca_apos_encerrar(self):
        self.client.force_login(self.prof_auth)
        url = reverse(
            'core:presenca_manual',
            args=[self.aula.pk, self.aluno.pk],
        )

        primeira = self.client.post(url, {'status': STATUS_PRESENCA_PRESENTE})
        self.assertRedirects(primeira, reverse('core:lista', args=[self.turma.pk]))
        presenca = Presenca.objects.get(aula=self.aula, aluno=self.aluno)
        self.assertEqual(presenca.status, STATUS_PRESENCA_PRESENTE)
        self.assertEqual(presenca.metodo, METODO_PRESENCA_MANUAL)

        self.client.post(reverse('core:aula_encerrar', args=[self.aula.pk]))
        resposta = self.client.post(url, {'status': STATUS_PRESENCA_ATRASO}, follow=True)

        presenca.refresh_from_db()
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(presenca.status, STATUS_PRESENCA_ATRASO)
        self.assertEqual(presenca.metodo, METODO_PRESENCA_MANUAL)
        self.assertContains(resposta, 'atraso')

    def test_aluno_nao_acessa_rotas_do_professor_para_aula(self):
        respostas = (
            self.client.get(reverse('core:prof_home')),
            self.client.get(reverse('core:aula_nova', args=[self.turma.pk])),
            self.client.post(
                reverse(
                    'core:presenca_manual',
                    args=[self.aula.pk, self.aluno.pk],
                ),
                {'status': STATUS_PRESENCA_PRESENTE},
            ),
        )

        self.assertTrue(all(resposta.status_code == 302 for resposta in respostas))
        self.assertFalse(
            Presenca.objects.filter(aula=self.aula, aluno=self.aluno).exists()
        )

    def test_outro_professor_nao_altera_presenca_da_aula(self):
        outra_auth = get_user_model().objects.create_user(
            username='outro-professor',
            password=secrets.token_urlsafe(12),
        )
        outro_usuario = Usuario.objects.create(
            auth_user=outra_auth,
            nome='Outro Professor',
            email='outro.professor@scope.test',
            senha_hash=outra_auth.password,
            telefone='0000000000',
            tipo_usuario='professor',
            status=True,
        )
        Professor.objects.create(
            usuario=outro_usuario,
            registro_funcional='OUTRO-PROF',
        )
        self.client.force_login(outra_auth)

        resposta = self.client.post(
            reverse(
                'core:presenca_manual',
                args=[self.aula.pk, self.aluno.pk],
            ),
            {'status': STATUS_PRESENCA_PRESENTE},
        )

        self.assertEqual(resposta.status_code, 404)
        self.assertFalse(
            Presenca.objects.filter(aula=self.aula, aluno=self.aluno).exists()
        )
