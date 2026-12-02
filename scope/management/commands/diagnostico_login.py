from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from scope.constants import STATUS_ATIVO, TIPO_ALUNO, TIPO_PROFESSOR
from scope.models import Aluno, Professor, Usuario


class Command(BaseCommand):
    help = 'Diagnostica regras de login por RA ou registro funcional, sem exibir senhas.'

    def add_arguments(self, parser):
        parser.add_argument(
            'identificador',
            help='RA do aluno ou registro funcional do professor.',
        )
        parser.add_argument(
            '--senha',
            help='Testa a senha fornecida sem exibi-la.',
        )

    def handle(self, *args, **options):
        identificador = options['identificador']
        senha = options.get('senha')
        aluno = Aluno.objects.select_related(
            'usuario', 'usuario__auth_user'
        ).filter(ra=identificador).first()
        professor = Professor.objects.select_related(
            'usuario', 'usuario__auth_user'
        ).filter(registro_funcional__iexact=identificador).first()
        usuario = (
            aluno.usuario
            if aluno
            else professor.usuario
            if professor
            else Usuario.objects.filter(email__iexact=identificador).select_related(
                'auth_user'
            ).first()
        )
        auth_user = (
            usuario.auth_user
            if usuario and usuario.auth_user_id
            else None
        )

        self.stdout.write(f'Identificador: {identificador}')
        self.stdout.write(f'Aluno encontrado: {"sim" if aluno else "não"}')
        self.stdout.write(f'Professor encontrado: {"sim" if professor else "não"}')
        self.stdout.write(f'Usuario encontrado: {"sim" if usuario else "não"}')
        if usuario:
            self.stdout.write(f'Usuario.status: {usuario.status}')
            self.stdout.write(f'Usuario.tipo_usuario: {usuario.tipo_usuario}')
        self.stdout.write(
            f'auth_user vinculado: {"sim" if auth_user else "não"}'
        )
        if auth_user:
            self.stdout.write(f'User.username: {auth_user.get_username()}')
            self.stdout.write(f'User.is_active: {auth_user.is_active}')
            self.stdout.write(
                'User tem senha utilizável: '
                f'{"sim" if auth_user.has_usable_password() else "não"}'
            )

        falhas = []
        if aluno:
            self._validar_usuario(
                falhas,
                usuario,
                auth_user,
                TIPO_ALUNO,
                identificador,
                senha,
                validar_username=True,
            )
        else:
            falhas.append('login de aluno falharia: aluno não encontrado pelo RA')

        if professor:
            self._validar_usuario(
                falhas,
                usuario,
                auth_user,
                TIPO_PROFESSOR,
                identificador,
                senha,
                validar_username=False,
            )
        else:
            falhas.append(
                'login de professor falharia: Professor não encontrado pelo registro funcional'
            )

        if senha is None:
            self.stdout.write('Senha não testada; use --senha para verificar check_password.')
        elif auth_user:
            self.stdout.write(
                f'Senha informada válida: {"sim" if auth_user.check_password(senha) else "não"}'
            )
        for falha in falhas:
            self.stdout.write(self.style.WARNING(f'Falha: {falha}'))
        if not falhas:
            self.stdout.write(self.style.SUCCESS('Nenhuma falha estrutural detectada.'))

    @staticmethod
    def _validar_usuario(
        falhas,
        usuario,
        auth_user,
        tipo_esperado,
        identificador,
        senha,
        validar_username,
    ):
        perfil = 'aluno' if tipo_esperado == TIPO_ALUNO else 'professor'
        if usuario is None:
            falhas.append(f'login de {perfil} falharia: Usuario não encontrado')
            return
        if auth_user is None:
            falhas.append(f'login de {perfil} falharia: Usuario sem auth_user')
            return
        if validar_username and auth_user.get_username() != identificador:
            falhas.append('login de aluno falharia: username do User diferente do RA')
        if usuario.status is not STATUS_ATIVO:
            falhas.append(f'login de {perfil} falharia: Usuario.status inativo')
        if usuario.tipo_usuario.strip().casefold() != tipo_esperado:
            falhas.append(
                f'login de {perfil} falharia: tipo_usuario diferente do esperado'
            )
        if not auth_user.is_active:
            falhas.append(f'login de {perfil} falharia: User.is_active falso')
        if not auth_user.has_usable_password():
            falhas.append(f'login de {perfil} falharia: User sem senha utilizável')
        elif senha is not None and not auth_user.check_password(senha):
            falhas.append(f'login de {perfil} falharia: senha incorreta')
