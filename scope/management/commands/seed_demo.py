from datetime import date, time

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from scope.constants import STATUS_ATIVO, TIPO_ALUNO, TIPO_PROFESSOR
from scope.models import Aluno, Disciplina, Matricula, PeriodoLetivo, Professor, Turma, Turno, Usuario


class Command(BaseCommand):
    help = 'Cria registros demonstrativos para testar login e cadastro.'

    def handle(self, *args, **options):
        ano = timezone.localdate().year
        senha_professor = 'ScopeDemo123!'
        senha_aluno = 'AlunoDemo123!'
        User = get_user_model()

        with transaction.atomic():
            turno, _ = Turno.objects.get_or_create(
                nome='Manhã',
                defaults={'horario_inicio': time(8, 0), 'horario_fim': time(12, 0)},
            )
            turma, _ = Turma.objects.get_or_create(
                turno=turno,
                nome='3ºD',
                ano_letivo=ano,
                defaults={'capacidade': 35, 'status': 'ativa'},
            )
            periodo, _ = PeriodoLetivo.objects.get_or_create(
                nome=f'Demonstração {ano}',
                ano_letivo=ano,
                defaults={
                    'data_inicio': date(ano, 1, 1),
                    'data_fim': date(ano, 12, 31),
                    'status': 'ativo',
                },
            )
            disciplina, _ = Disciplina.objects.get_or_create(
                nome='Matemática',
                defaults={'carga_horaria': 80},
            )

            professor_auth = self._get_auth_user(
                User,
                'PROF-DEMO-001',
                'professor.demo@scope.test',
                senha_professor,
            )
            professor_usuario, _ = Usuario.objects.get_or_create(
                email='professor.demo@scope.test',
                defaults={
                    'nome': 'Professor Demonstração',
                    'senha_hash': professor_auth.password,
                    'telefone': '0000000000',
                    'tipo_usuario': TIPO_PROFESSOR,
                    'status': STATUS_ATIVO,
                },
            )
            self._link_auth_user(professor_usuario, professor_auth, TIPO_PROFESSOR)
            Professor.objects.get_or_create(
                usuario=professor_usuario,
                defaults={'registro_funcional': 'PROF-DEMO-001'},
            )

            ras_cadastro = []
            alunos = (
                ('300000000001', 'aluno.demo1@scope.test', 'Aluno Demonstração 1', True),
                ('300000000002', 'aluno.demo2@scope.test', 'Aluno Demonstração 2', False),
                ('300000000003', 'aluno.demo3@scope.test', 'Aluno Demonstração 3', False),
            )
            for indice, (ra, email, nome, com_senha) in enumerate(alunos, start=1):
                auth_user = None
                if com_senha:
                    auth_user = self._get_auth_user(User, ra, email, senha_aluno)

                usuario, _ = Usuario.objects.get_or_create(
                    email=email,
                    defaults={
                        'nome': nome,
                        'senha_hash': auth_user.password if auth_user else '',
                        'telefone': '0000000000',
                        'tipo_usuario': TIPO_ALUNO,
                        'status': STATUS_ATIVO,
                    },
                )
                if auth_user:
                    self._link_auth_user(usuario, auth_user, TIPO_ALUNO)

                aluno, _ = Aluno.objects.get_or_create(
                    ra=ra,
                    defaults={
                        'usuario': usuario,
                        'cpf': f'9000000000{indice}',
                        'data_nascimento': date(2008, indice, 1),
                        'endereco': 'Endereço de demonstração',
                    },
                )
                Matricula.objects.get_or_create(
                    aluno=aluno,
                    turma=turma,
                    defaults={'data_matricula': timezone.localdate(), 'status': 'ativa'},
                )
                if not com_senha and usuario.auth_user_id is None:
                    ras_cadastro.append(ra)

        self.stdout.write(self.style.SUCCESS('Dados de demonstração prontos.'))
        self.stdout.write(f'Professor: registro PROF-DEMO-001 | e-mail professor.demo@scope.test | senha {senha_professor}')
        self.stdout.write(f'Aluno com login: RA 300000000001 | senha {senha_aluno}')
        self.stdout.write(f'RAs disponíveis para cadastro: {", ".join(ras_cadastro)}')

    @staticmethod
    def _get_auth_user(User, username, email, password):
        auth_user, _ = User.objects.get_or_create(
            username=username,
            defaults={'email': email},
        )
        alterado = False
        if not auth_user.check_password(password):
            auth_user.set_password(password)
            alterado = True
        if auth_user.email != email:
            auth_user.email = email
            alterado = True
        if not auth_user.is_active:
            auth_user.is_active = True
            alterado = True
        if alterado:
            auth_user.save(update_fields=['password', 'email', 'is_active'])
        return auth_user

    @staticmethod
    def _link_auth_user(usuario, auth_user, tipo_usuario):
        if usuario.auth_user_id not in (None, auth_user.pk):
            raise CommandError(
                f'O usuário demonstrativo {usuario.email} está vinculado a outra conta Django.'
            )
        usuario.auth_user = auth_user
        usuario.senha_hash = auth_user.password
        usuario.tipo_usuario = tipo_usuario
        usuario.status = STATUS_ATIVO
        usuario.save(update_fields=['auth_user', 'senha_hash', 'tipo_usuario', 'status'])
