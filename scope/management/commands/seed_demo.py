from datetime import date, datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from scope.constants import (
    METODO_PRESENCA_QR,
    STATUS_ATIVO,
    STATUS_PRESENCA_ATRASO,
    STATUS_PRESENCA_FALTA,
    STATUS_PRESENCA_PRESENTE,
    TIPO_ALUNO,
    TIPO_GESTAO,
    TIPO_PROFESSOR,
)
from scope.models import (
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
    Turma,
    Turno,
    Usuario,
)


class Command(BaseCommand):
    help = 'Cria registros demonstrativos para testar login e cadastro.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset-senhas',
            action='store_true',
            help='Redefine as senhas das contas de demonstração com login.',
        )

    def handle(self, *args, **options):
        ano = timezone.localdate().year
        senha_professor = 'ScopeDemo123!'
        senha_aluno = 'AlunoDemo123!'
        reset_senhas = options.get('reset_senhas', False)
        User = get_user_model()

        with transaction.atomic():
            turno, _ = self._get_or_update(
                Turno,
                {
                    'nome': 'Manhã',
                },
                {
                    'horario_inicio': time(8, 0),
                    'horario_fim': time(12, 0),
                },
            )
            turma, _ = self._get_or_update(
                Turma,
                {'turno': turno, 'nome': '3ºD', 'ano_letivo': ano},
                {'capacidade': 35, 'status': 'ativa'},
            )
            periodo, _ = self._get_or_update(
                PeriodoLetivo,
                {'nome': f'Demonstração {ano}', 'ano_letivo': ano},
                {
                    'data_inicio': date(ano, 1, 1),
                    'data_fim': date(ano, 12, 31),
                    'status': 'ativo',
                },
            )
            disciplina, _ = self._get_or_update(
                Disciplina, {'nome': 'Matemática'}, {'carga_horaria': 80}
            )
            disciplina_secundaria, _ = self._get_or_update(
                Disciplina, {'nome': 'Português'}, {'carga_horaria': 80}
            )

            professor = Professor.objects.filter(
                registro_funcional='PROF-DEMO-001'
            ).select_related('usuario', 'usuario__auth_user').first()
            professor_usuario = (
                professor.usuario
                if professor
                else Usuario.objects.filter(email='professor.demo@scope.test').first()
            )
            professor_auth = self._get_auth_user(
                User,
                'PROF-DEMO-001',
                'professor.demo@scope.test',
                senha_professor,
                auth_user=professor_usuario.auth_user if professor_usuario else None,
                email_anterior=professor_usuario.email if professor_usuario else None,
                reset_senha=reset_senhas,
            )
            professor_usuario = self._get_or_update_usuario(
                email='professor.demo@scope.test',
                defaults={
                    'nome': 'Professor Demonstração',
                    'senha_hash': professor_auth.password,
                    'telefone': '0000000000',
                    'tipo_usuario': TIPO_PROFESSOR,
                    'status': STATUS_ATIVO,
                },
                usuario=professor_usuario,
            )
            self._link_auth_user(professor_usuario, professor_auth, TIPO_PROFESSOR)
            professor, _ = self._get_or_update(
                Professor,
                {'registro_funcional': 'PROF-DEMO-001'},
                {'usuario': professor_usuario},
            )

            aluno_com_senha = None
            ras_cadastro = []
            senhas_alunos = []
            alunos = (
                ('00001117551027', '00001117551027sp@al.educacao.sp.gov.br', 'Caio', True),
                ('00001103612700', 'aluno.demo2@scope.test', 'Lucca', False),
                ('0001142591876', 'aluno.demo3@scope.test', 'Manoel', False),
            )
            for indice, (ra, email, nome, com_senha) in enumerate(alunos, start=1):
                cpf = f'9000000000{indice}'
                aluno = self._find_aluno(ra, cpf)
                usuario = (
                    aluno.usuario
                    if aluno
                    else Usuario.objects.filter(email=email).first()
                )
                auth_user = None
                if com_senha or (usuario and usuario.auth_user_id):
                    auth_user = self._get_auth_user(
                        User,
                        ra,
                        email,
                        senha_aluno if com_senha else '',
                        auth_user=usuario.auth_user if usuario else None,
                        email_anterior=usuario.email if usuario else None,
                        reset_senha=reset_senhas and com_senha,
                    )

                senha_hash = ''
                if auth_user:
                    senha_hash = auth_user.password
                elif usuario and usuario.auth_user_id:
                    senha_hash = usuario.auth_user.password
                usuario = self._get_or_update_usuario(
                    email=email,
                    defaults={
                        'nome': nome,
                        'senha_hash': senha_hash,
                        'telefone': '0000000000',
                        'tipo_usuario': TIPO_ALUNO,
                        'status': STATUS_ATIVO,
                    },
                    usuario=usuario,
                )
                if auth_user:
                    self._link_auth_user(usuario, auth_user, TIPO_ALUNO)

                campos_aluno = {
                    'usuario': usuario,
                    'ra': ra,
                    'cpf': cpf,
                    'data_nascimento': date(2008, indice, 1),
                    'endereco': 'Endereço de demonstração',
                }
                if aluno:
                    aluno, _ = self._get_or_update(Aluno, {'pk': aluno.pk}, campos_aluno)
                else:
                    aluno = Aluno.objects.create(**campos_aluno)
                if com_senha:
                    aluno_com_senha = aluno
                if com_senha:
                    senha_teste = senha_aluno
                elif usuario.auth_user_id:
                    senha_teste = 'Senha existente preservada'
                else:
                    senha_teste = 'Cadastro necessário'
                senhas_alunos.append((ra, senha_teste))
                Matricula.objects.get_or_create(
                    aluno=aluno,
                    turma=turma,
                    defaults={'data_matricula': timezone.localdate(), 'status': 'ativa'},
                )
                if not com_senha and usuario.auth_user_id is None:
                    ras_cadastro.append(ra)

            alocacoes = {}
            for disciplina_aula in (disciplina, disciplina_secundaria):
                alocacoes[disciplina_aula.pk], _ = AlocacaoProfessor.objects.get_or_create(
                    professor=professor,
                    turma=turma,
                    disciplina=disciplina_aula,
                    periodo=periodo,
                )

            hoje = timezone.localdate()
            situacoes = (
                [STATUS_PRESENCA_PRESENTE] * 14
                + [STATUS_PRESENCA_FALTA] * 3
                + [STATUS_PRESENCA_ATRASO] * 3
            )
            for indice, status in enumerate(situacoes):
                data_aula = hoje - timedelta(days=indice + 1)
                alocacao = alocacoes[
                    disciplina.pk if indice % 2 == 0 else disciplina_secundaria.pk
                ]
                aula, _ = Aula.objects.get_or_create(
                    alocacao=alocacao,
                    data_aula=data_aula,
                    hora_inicio=time(8, 0),
                    defaults={
                        'hora_fim': time(8, 50),
                        'conteudo': 'Aula demonstrativa',
                    },
                )
                Presenca.objects.get_or_create(
                    aula=aula,
                    aluno=aluno_com_senha,
                    defaults={
                        'status': status,
                        'registrada_em': timezone.make_aware(
                            datetime.combine(data_aula, time(8, 15))
                        ),
                        'metodo': METODO_PRESENCA_QR,
                    },
                )

            cargo, _ = self._get_or_update(
                Cargo,
                {'nome_cargo': 'Coordenação demonstrativa', 'setor': 'Gestão'},
                {},
            )
            gestao = Gestao.objects.filter(cargo=cargo).select_related('usuario').first()
            gestao_usuario = (
                gestao.usuario
                if gestao
                else Usuario.objects.filter(email='gestao.demo@scope.test').first()
            )
            senha_gestao = (
                gestao_usuario.auth_user.password
                if gestao_usuario and gestao_usuario.auth_user_id
                else ''
            )
            gestao_usuario = self._get_or_update_usuario(
                email='gestao.demo@scope.test',
                defaults={
                    'nome': 'Gestão Demonstração',
                    'senha_hash': senha_gestao,
                    'telefone': '0000000000',
                    'tipo_usuario': TIPO_GESTAO,
                    'status': STATUS_ATIVO,
                },
                usuario=gestao_usuario,
            )
            gestao, _ = self._get_or_update(
                Gestao, {'usuario': gestao_usuario}, {'cargo': cargo}
            )
            avisos_demo = (
                ('Calendário escolar', 'Consulte o calendário atualizado do período letivo.'),
                ('Reunião de turma', 'A reunião da turma será realizada na próxima semana.'),
                ('Lembrete de frequência', 'Acompanhe sua frequência pelo aplicativo Scope.'),
            )
            for dias_atras, (titulo, descricao) in enumerate(avisos_demo):
                Aviso.objects.get_or_create(
                    gestao=gestao,
                    titulo=titulo,
                    defaults={
                        'descricao': descricao,
                        'publicado_em': timezone.now() - timedelta(days=dias_atras),
                    },
                )

        self.stdout.write(self.style.SUCCESS('Dados de demonstração prontos.'))
        self.stdout.write('')
        self.stdout.write('Perfil | RA ou registro funcional | Senha de teste')
        self.stdout.write(f'Professor | PROF-DEMO-001 | {senha_professor}')
        for ra, senha_teste in senhas_alunos:
            self.stdout.write(f'Aluno | {ra} | {senha_teste}')
        if not reset_senhas:
            self.stdout.write(
                'Contas existentes mantêm a senha atual; use --reset-senhas '
                'para aplicar as senhas de teste.'
            )
        self.stdout.write(f'RAs disponíveis para cadastro: {", ".join(ras_cadastro)}')

    @staticmethod
    def _get_or_update(model, lookup, defaults):
        obj = model.objects.filter(**lookup).first()
        if obj is None:
            return model.objects.create(**lookup, **defaults), True

        alterados = []
        for campo, valor in defaults.items():
            if getattr(obj, campo) != valor:
                setattr(obj, campo, valor)
                alterados.append(campo)
        if alterados:
            obj.save(update_fields=alterados)
        return obj, False

    @staticmethod
    def _find_aluno(ra, cpf):
        alunos = Aluno.objects.filter(Q(ra=ra) | Q(cpf=cpf))
        if alunos.count() > 1:
            raise CommandError(
                f'RA {ra} e CPF {cpf} identificam alunos diferentes; '
                'corrija os registros antes de executar o seed.'
            )
        return alunos.first()

    @staticmethod
    def _get_or_update_usuario(email, defaults, usuario=None):
        if usuario is None:
            usuario = Usuario.objects.filter(email=email).first()
        if usuario is None:
            return Usuario.objects.create(email=email, **defaults)

        conflito_email = Usuario.objects.filter(email=email).exclude(pk=usuario.pk).exists()
        if conflito_email:
            raise CommandError(
                f'O e-mail demonstrativo {email} já pertence a outro usuário Scope.'
            )
        alterados = []
        for campo, valor in {'email': email, **defaults}.items():
            if getattr(usuario, campo) != valor:
                setattr(usuario, campo, valor)
                alterados.append(campo)
        if alterados:
            usuario.save(update_fields=alterados)
        return usuario

    def _get_auth_user(
        self,
        User,
        username,
        email,
        password,
        auth_user=None,
        email_anterior=None,
        reset_senha=False,
    ):
        if auth_user is None:
            emails = [email]
            if email_anterior and email_anterior != email:
                emails.append(email_anterior)
            auth_users = User.objects.filter(email__in=emails).distinct()
            if auth_users.count() > 1:
                raise CommandError(
                    f'Mais de uma conta Django corresponde ao usuário demonstrativo {email}.'
                )
            auth_user = auth_users.first()
        if auth_user is None:
            auth_user = User.objects.filter(username=username).first()

        if auth_user is None:
            auth_user = User.objects.create_user(
                username=username,
                email=email,
                password=password,
            )

        outro_usuario = User.objects.filter(username=username).exclude(pk=auth_user.pk).exists()
        alterados = []
        if outro_usuario:
            self.stdout.write(
                self.style.WARNING(
                    f'Aviso: não foi possível sincronizar o username para {username}; '
                    'esse login já pertence a outra conta Django.'
                )
            )
        elif auth_user.get_username() != username:
            auth_user.username = username
            alterados.append('username')
        if reset_senha:
            auth_user.set_password(password)
            alterados.append('password')
        if auth_user.email != email:
            auth_user.email = email
            alterados.append('email')
        if not auth_user.is_active:
            auth_user.is_active = True
            alterados.append('is_active')
        if alterados:
            auth_user.save(update_fields=alterados)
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
