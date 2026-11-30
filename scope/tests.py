from datetime import date
from io import StringIO
import secrets

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .models import Aluno, Cargo, Gestao, Matricula, Professor, TentativaLogin, Usuario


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

        self.assertEqual(Usuario.objects.count(), 4)
        self.assertEqual(Aluno.objects.count(), 3)
        self.assertEqual(Matricula.objects.count(), 3)
        self.assertEqual(get_user_model().objects.count(), 2)
        self.assertRegex(saida.getvalue(), r'Professor: registro PROF-DEMO-001 \| e-mail .* \| senha .+')
