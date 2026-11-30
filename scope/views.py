from functools import wraps

from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login as auth_login, logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .constants import STATUS_ATIVO, TIPO_ALUNO, TIPO_GESTAO, TIPO_PROFESSOR
from .forms import CadastroAlunoForm, LoginAlunoForm, LoginProfessorForm
from .models import Aluno, Gestao, Professor, TentativaLogin, Usuario


def _tipo_corresponde(usuario, tipo):
    return usuario.tipo_usuario.strip().casefold() == tipo


def _registrar_tentativa(request, identificador, sucesso, usuario=None):
    TentativaLogin.objects.create(
        usuario=usuario,
        identificador=str(identificador)[:150],
        ip=request.META.get('REMOTE_ADDR') or '0.0.0.0',
        ocorreu_em=timezone.now(),
        sucesso=sucesso,
    )


def _aluno_por_ra(ra):
    return Aluno.objects.select_related('usuario', 'usuario__auth_user').filter(ra=ra).first()


def _usuario_e_tipo_staff(identificador):
    professor = Professor.objects.select_related(
        'usuario', 'usuario__auth_user'
    ).filter(
        Q(registro_funcional__iexact=identificador)
        | Q(usuario__email__iexact=identificador)
    ).first()
    if professor:
        return professor.usuario, TIPO_PROFESSOR

    gestao = Gestao.objects.select_related(
        'usuario', 'usuario__auth_user'
    ).filter(usuario__email__iexact=identificador).first()
    if gestao:
        return gestao.usuario, TIPO_GESTAO

    usuario = Usuario.objects.filter(email__iexact=identificador).first()
    return usuario, None


def aluno_required(view_func):
    @login_required(login_url='core:login')
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        usuario = getattr(request.user, 'usuario_scope', None)
        autorizado = (
            usuario is not None
            and usuario.status is STATUS_ATIVO
            and _tipo_corresponde(usuario, TIPO_ALUNO)
            and Aluno.objects.filter(usuario=usuario).exists()
        )
        if not autorizado:
            messages.error(request, 'Acesso restrito a alunos.')
            return redirect('core:login')
        return view_func(request, *args, **kwargs)

    return _wrapped


def professor_required(view_func):
    @login_required(login_url='core:login')
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        usuario = getattr(request.user, 'usuario_scope', None)
        autorizado = (
            usuario is not None
            and usuario.status is STATUS_ATIVO
            and (
                (_tipo_corresponde(usuario, TIPO_PROFESSOR)
                 and Professor.objects.filter(usuario=usuario).exists())
                or (_tipo_corresponde(usuario, TIPO_GESTAO)
                    and Gestao.objects.filter(usuario=usuario).exists())
            )
        )
        if not autorizado:
            messages.error(request, 'Acesso restrito a professores e gestão.')
            return redirect('core:login')
        return view_func(request, *args, **kwargs)

    return _wrapped


def splash(request):
    return render(request, 'core/splash.html')


def login(request):
    return render(request, 'core/login.html')


def aluno_login(request):
    form = LoginAlunoForm(request.POST or None)
    if request.method == 'POST':
        identificador = request.POST.get('ra', '')
        aluno = _aluno_por_ra(identificador)
        if form.is_valid():
            identificador = form.cleaned_data['ra']
            aluno = _aluno_por_ra(identificador)
            autenticado = authenticate(
                request,
                username=identificador,
                password=form.cleaned_data['senha'],
            )
            sucesso = bool(
                aluno
                and aluno.usuario.status is STATUS_ATIVO
                and _tipo_corresponde(aluno.usuario, TIPO_ALUNO)
                and aluno.usuario.auth_user_id
                and autenticado
                and autenticado.is_active
                and aluno.usuario.auth_user_id == autenticado.pk
            )
            _registrar_tentativa(
                request,
                identificador,
                sucesso,
                aluno.usuario if aluno else None,
            )
            if sucesso:
                auth_login(request, autenticado)
                return redirect('core:home')
            messages.error(request, 'RA ou senha inválidos, ou conta inativa.')
        else:
            _registrar_tentativa(
                request,
                identificador,
                False,
                aluno.usuario if aluno else None,
            )
            messages.error(request, 'Verifique o RA e a senha informados.')
    return render(request, 'core/aluno_login.html', {'form': form})


def prof_login(request):
    form = LoginProfessorForm(request.POST or None)
    if request.method == 'POST':
        identificador = request.POST.get('usuario', '')
        usuario_scope, tipo = _usuario_e_tipo_staff(identificador)
        if form.is_valid():
            identificador = form.cleaned_data['usuario']
            usuario_scope, tipo = _usuario_e_tipo_staff(identificador)
            auth_user = usuario_scope.auth_user if usuario_scope and usuario_scope.auth_user_id else None
            autenticado = authenticate(
                request,
                username=auth_user.get_username() if auth_user else identificador,
                password=form.cleaned_data['senha'],
            )
            sucesso = bool(
                usuario_scope
                and tipo
                and usuario_scope.status is STATUS_ATIVO
                and _tipo_corresponde(usuario_scope, tipo)
                and auth_user
                and auth_user.is_active
                and autenticado
                and autenticado.is_active
                and auth_user.pk == autenticado.pk
            )
            _registrar_tentativa(request, identificador, sucesso, usuario_scope)
            if sucesso:
                auth_login(request, autenticado)
                return redirect('core:prof_home')
            messages.error(request, 'Registro funcional/e-mail ou senha inválidos, ou conta inativa.')
        else:
            _registrar_tentativa(request, identificador, False, usuario_scope)
            messages.error(request, 'Verifique o identificador e a senha informados.')
    return render(request, 'core/prof_login.html', {'form': form})


def cadastro(request):
    form = CadastroAlunoForm(request.POST or None)
    if request.method == 'POST':
        if not form.is_valid():
            messages.error(request, 'Verifique os dados informados.')
            return render(request, 'core/cadastro.html', {'form': form})

        ra = form.cleaned_data['ra']
        User = get_user_model()
        falha = False
        try:
            with transaction.atomic():
                aluno = Aluno.objects.select_for_update().select_related('usuario').filter(ra=ra).first()
                if (
                    aluno is None
                    or aluno.usuario.auth_user_id is not None
                    or User.objects.filter(username=ra).exists()
                ):
                    falha = True
                else:
                    auth_user = User(username=ra, email=aluno.usuario.email)
                    auth_user.set_password(form.cleaned_data['senha'])
                    auth_user.save()
                    aluno.usuario.auth_user = auth_user
                    aluno.usuario.senha_hash = auth_user.password
                    aluno.usuario.save(update_fields=['auth_user', 'senha_hash'])
        except IntegrityError:
            if User.objects.filter(username=ra).exists():
                falha = True
            else:
                raise

        if falha:
            messages.error(request, 'RA não encontrado ou já cadastrado')
            return render(request, 'core/cadastro.html', {'form': form})

        messages.success(request, 'Cadastro realizado. Entre com seu RA e senha.')
        return redirect('core:aluno_login')
    return render(request, 'core/cadastro.html', {'form': form})


@require_POST
def sair(request):
    auth_logout(request)
    messages.success(request, 'Você saiu da sua conta.')
    return redirect('core:login')


@aluno_required
def home(request):
    return render(
        request,
        'core/home.html',
        {'nome': request.user.usuario_scope.nome},
    )


@professor_required
def prof_home(request):
    return render(
        request,
        'core/prof_home.html',
        {'nome': request.user.usuario_scope.nome},
    )
