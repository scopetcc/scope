from datetime import date, time
from io import StringIO
import secrets

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .constants import (
    METODO_PRESENCA_QR,
    STATUS_PRESENCA_ATRASO,
    STATUS_PRESENCA_FALTA,
    STATUS_PRESENCA_PRESENTE,
)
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
