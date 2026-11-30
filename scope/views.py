import json
import unicodedata
from functools import wraps
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login as auth_login, logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST

from .constants import (
    META_FREQUENCIA_PERCENTUAL,
    STATUS_ATIVO,
    STATUS_PRESENCA_ATRASO,
    STATUS_PRESENCA_FALTA,
    STATUS_PRESENCA_PRESENTE,
    TIPO_ALUNO,
    TIPO_GESTAO,
    TIPO_PROFESSOR,
    VALIDADE_LOCALIZACAO_MINUTOS,
)
from .forms import CadastroAlunoForm, LoginAlunoForm, LoginProfessorForm
from .models import Aluno, Aviso, Gestao, Presenca, Professor, TentativaLogin, Usuario


LOCALIZACAO_SESSAO = 'scope_localizacao_confirmada'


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
        {'nome': _nome_primeiro(request.user.usuario_scope)},
    )


@professor_required
def prof_home(request):
    return render(
        request,
        'core/prof_home.html',
        {'nome': request.user.usuario_scope.nome},
    )


def _nome_primeiro(usuario):
    partes = usuario.nome.split()
    return partes[0] if partes else ''


def _rota_home(usuario):
    if _tipo_corresponde(usuario, TIPO_ALUNO):
        return 'core:home'
    return 'core:prof_home'


def _usuario_scope_ativo(request):
    usuario = getattr(request.user, 'usuario_scope', None)
    if usuario is None or usuario.status is not STATUS_ATIVO:
        return None
    if _tipo_corresponde(usuario, TIPO_ALUNO):
        return usuario if Aluno.objects.filter(usuario=usuario).exists() else None
    if _tipo_corresponde(usuario, TIPO_PROFESSOR):
        return usuario if Professor.objects.filter(usuario=usuario).exists() else None
    if _tipo_corresponde(usuario, TIPO_GESTAO):
        return usuario if Gestao.objects.filter(usuario=usuario).exists() else None
    return None


def _iniciais(nome):
    return ''.join(parte[0] for parte in nome.split()[:2]).upper()


@aluno_required
def freq(request):
    aluno = Aluno.objects.get(usuario=request.user.usuario_scope)
    presencas = Presenca.objects.filter(
        aluno=aluno,
        status__in=(
            STATUS_PRESENCA_PRESENTE,
            STATUS_PRESENCA_ATRASO,
            STATUS_PRESENCA_FALTA,
        ),
    )
    total = presencas.count()
    comparecimentos = presencas.filter(
        status__in=(STATUS_PRESENCA_PRESENTE, STATUS_PRESENCA_ATRASO)
    ).count()
    percentual_geral = round(comparecimentos * 100 / total) if total else 0

    por_disciplina = presencas.values(
        'aula__alocacao__disciplina__id_disciplina',
        'aula__alocacao__disciplina__nome',
    ).annotate(
        total=Count('pk'),
        comparecimentos=Count(
            'pk',
            filter=Q(status__in=(STATUS_PRESENCA_PRESENTE, STATUS_PRESENCA_ATRASO)),
        ),
    ).order_by('aula__alocacao__disciplina__nome')
    disciplinas = [
        {
            'nome': linha['aula__alocacao__disciplina__nome'],
            'percentual': round(linha['comparecimentos'] * 100 / linha['total']),
        }
        for linha in por_disciplina
    ]

    hoje = timezone.localdate()
    mes_atual = presencas.filter(
        aula__data_aula__year=hoje.year,
        aula__data_aula__month=hoje.month,
    )
    mes = {
        'presencas': mes_atual.filter(status=STATUS_PRESENCA_PRESENTE).count(),
        'faltas': mes_atual.filter(status=STATUS_PRESENCA_FALTA).count(),
        'atrasos': mes_atual.filter(status=STATUS_PRESENCA_ATRASO).count(),
    }
    return render(
        request,
        'core/freq.html',
        {
            'geral': {'percentual': percentual_geral},
            'disciplinas': disciplinas,
            'mes': mes,
            'meta': META_FREQUENCIA_PERCENTUAL,
        },
    )


@aluno_required
def avisos(request):
    return render(
        request,
        'core/avisos.html',
        {
            'avisos': Aviso.objects.order_by('-publicado_em'),
            'voltar': _rota_home(request.user.usuario_scope),
        },
    )


@login_required(login_url='core:login')
def config(request):
    usuario = _usuario_scope_ativo(request)
    if usuario is None:
        messages.error(request, 'Acesso restrito a uma conta ativa do Scope.')
        return redirect('core:login')

    aluno = Aluno.objects.filter(usuario=usuario).first()
    professor = Professor.objects.filter(usuario=usuario).first()
    ident = f'RA: {aluno.ra}' if aluno else (
        f'Registro: {professor.registro_funcional}' if professor else 'Gestão'
    )
    return render(
        request,
        'core/config.html',
        {
            'nome': usuario.nome,
            'ident': ident,
            'iniciais': _iniciais(usuario.nome),
            'voltar': _rota_home(usuario),
        },
    )


def _pagina_institucional(request, template):
    usuario = _usuario_scope_ativo(request)
    if usuario is None:
        messages.error(request, 'Acesso restrito a uma conta ativa do Scope.')
        return redirect('core:login')
    return render(request, template, {'voltar': _rota_home(usuario)})


@login_required(login_url='core:login')
def sobre(request):
    return _pagina_institucional(request, 'core/sobre.html')


@login_required(login_url='core:login')
def politica(request):
    return _pagina_institucional(request, 'core/politica.html')


@login_required(login_url='core:login')
def termo(request):
    return _pagina_institucional(request, 'core/termo.html')


@aluno_required
def loc(request):
    if request.method == 'POST':
        try:
            latitude = Decimal(request.POST.get('lat', ''))
            longitude = Decimal(request.POST.get('lon', ''))
        except (InvalidOperation, TypeError, ValueError):
            latitude = longitude = None

        if (
            latitude is None
            or longitude is None
            or not latitude.is_finite()
            or not longitude.is_finite()
            or not Decimal('-90') <= latitude <= Decimal('90')
            or not Decimal('-180') <= longitude <= Decimal('180')
        ):
            request.session.pop(LOCALIZACAO_SESSAO, None)
            messages.error(request, 'Localização inválida. Tente novamente.')
            return render(request, 'core/loc.html', status=400)

        request.session[LOCALIZACAO_SESSAO] = {
            'latitude': str(latitude),
            'longitude': str(longitude),
            'confirmada_em': timezone.now().isoformat(),
        }
        return redirect('core:locok')
    return render(request, 'core/loc.html')


def _localizacao_valida(request):
    dados = request.session.get(LOCALIZACAO_SESSAO)
    if not isinstance(dados, dict):
        return False
    data_confirmacao = dados.get('confirmada_em')
    if not isinstance(data_confirmacao, str):
        return False
    confirmada_em = parse_datetime(data_confirmacao)
    if confirmada_em is None:
        return False
    if timezone.is_naive(confirmada_em):
        confirmada_em = timezone.make_aware(confirmada_em)
    idade = timezone.now() - confirmada_em
    return timedelta(0) <= idade <= timedelta(minutes=VALIDADE_LOCALIZACAO_MINUTOS)


@aluno_required
def locok(request):
    if not _localizacao_valida(request):
        messages.error(request, 'Confirme sua localização para continuar.')
        return redirect('core:loc')
    return render(request, 'core/locok.html')


@aluno_required
def chat(request):
    return render(
        request,
        'core/chat.html',
        {
            'nome': _nome_primeiro(request.user.usuario_scope),
            'voltar': _rota_home(request.user.usuario_scope),
        },
    )


def _normalizar_texto(texto):
    sem_acentos = unicodedata.normalize('NFKD', texto)
    return ''.join(caractere for caractere in sem_acentos if not unicodedata.combining(caractere)).casefold()


@aluno_required
@require_POST
def chat_api(request):
    try:
        dados = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({'erro': 'Envie um JSON válido.'}, status=400)
    if not isinstance(dados, dict) or not isinstance(dados.get('q'), str):
        return JsonResponse({'erro': 'Informe a pergunta no campo q.'}, status=400)

    pergunta = _normalizar_texto(dados['q'])
    aluno = Aluno.objects.get(usuario=request.user.usuario_scope)
    if 'frequ' in pergunta:
        resposta = f'Sua frequência geral é {_percentual_frequencia(aluno)}%.'
    elif 'aviso' in pergunta:
        aviso = Aviso.objects.order_by('-publicado_em').first()
        resposta = (
            f'Último aviso: {aviso.titulo} ({timezone.localtime(aviso.publicado_em):%d/%m/%Y}).'
            if aviso
            else 'Ainda não há avisos.'
        )
    elif 'qr' in pergunta or 'presen' in pergunta:
        resposta = 'Para registrar presença, leia o QR Code exibido pelo professor ou informe o token da aula.'
    elif 'localiza' in pergunta:
        resposta = 'Antes de registrar presença, toque em Confirmação de localização e permita o acesso ao GPS.'
    else:
        resposta = 'Posso ajudar com frequência, avisos e localização. Sobre qual assunto?'
    return JsonResponse({'resposta': resposta})


def _percentual_frequencia(aluno):
    registros = Presenca.objects.filter(
        aluno=aluno,
        status__in=(
            STATUS_PRESENCA_PRESENTE,
            STATUS_PRESENCA_ATRASO,
            STATUS_PRESENCA_FALTA,
        ),
    )
    total = registros.count()
    comparecimentos = registros.filter(
        status__in=(STATUS_PRESENCA_PRESENTE, STATUS_PRESENCA_ATRASO)
    ).count()
    return round(comparecimentos * 100 / total) if total else 0


@aluno_required
def qr(request):
    return render(request, 'core/qr.html')


@aluno_required
def token(request):
    if request.method == 'POST':
        messages.info(request, 'O registro de presença por token ainda não está conectado.')
    return render(request, 'core/token.html')
