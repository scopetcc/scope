import json
import logging
import re
import unicodedata
from datetime import datetime, timedelta
from io import BytesIO
from functools import wraps
from decimal import Decimal, InvalidOperation

import qrcode
import qrcode.image.svg
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login as auth_login, logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_POST

from .constants import (
    META_FREQUENCIA_PERCENTUAL,
    METODO_PRESENCA_MANUAL,
    METODO_PRESENCA_QR,
    RAIO_PADRAO_METROS,
    STATUS_ATIVO,
    STATUS_PRESENCA_ATRASO,
    STATUS_PRESENCA_FALTA,
    STATUS_PRESENCA_PRESENTE,
    TIPO_ALUNO,
    TIPO_GESTAO,
    TIPO_PROFESSOR,
    VALIDADE_LOCALIZACAO_MINUTOS,
    VALIDADE_TOKEN_MINUTOS,
    TOLERANCIA_ATRASO_MINUTOS,
)
from .forms import AulaNovaForm, CadastroAlunoForm, LoginAlunoForm, LoginProfessorForm
from .models import (
    Aluno,
    AlocacaoProfessor,
    Aula,
    Aviso,
    Gestao,
    Matricula,
    Presenca,
    Professor,
    TentativaLogin,
    TokenChamada,
    Turma,
    Turno,
    Usuario,
)
from .services import criar_token_chamada, token_corresponde, token_para_exibicao
from .utils import distancia_haversine_metros


LOCALIZACAO_SESSAO = 'scope_localizacao_confirmada'
NOME_TOKEN_PADRAO = re.compile(r'^[0-9A-Z]{6}$')
logger = logging.getLogger(__name__)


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


def _next_seguro(request):
    destino = request.POST.get('next') or request.GET.get('next', '')
    if destino and url_has_allowed_host_and_scheme(
        destino,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return destino
    return ''


def login(request):
    return render(request, 'core/login.html', {'next': _next_seguro(request)})


def aluno_login(request):
    form = LoginAlunoForm(request.POST or None)
    proximo = _next_seguro(request)
    if request.method == 'POST':
        identificador = request.POST.get('ra', '')
        aluno = _aluno_por_ra(identificador)
        if form.is_valid():
            identificador = form.cleaned_data['ra']
            aluno = _aluno_por_ra(identificador)
            motivos_falha = []
            if aluno is None:
                motivos_falha.append('aluno não encontrado pelo RA')

            usuario = aluno.usuario if aluno else None
            auth_user = (
                usuario.auth_user
                if usuario and usuario.auth_user_id
                else None
            )
            if usuario and auth_user is None:
                motivos_falha.append('Usuario sem auth_user')
            if auth_user and auth_user.get_username() != identificador:
                motivos_falha.append('username do User diferente do RA')
            if usuario and usuario.status is not STATUS_ATIVO:
                motivos_falha.append('status inativo')
            if usuario and not _tipo_corresponde(usuario, TIPO_ALUNO):
                motivos_falha.append('tipo_usuario diferente do esperado')
            if auth_user and not auth_user.is_active:
                motivos_falha.append('User.is_active falso')
            senha_correta = bool(
                auth_user and auth_user.check_password(form.cleaned_data['senha'])
            )
            if auth_user and not senha_correta:
                motivos_falha.append('senha incorreta')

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
            if not sucesso and not motivos_falha:
                motivos_falha.append(
                    'autenticação Django não retornou o auth_user vinculado'
                )
            if not sucesso:
                for motivo in motivos_falha:
                    logger.info(
                        'Falha no login de aluno (RA=%s): %s',
                        identificador,
                        motivo,
                    )
            _registrar_tentativa(
                request,
                identificador,
                sucesso,
                aluno.usuario if aluno else None,
            )
            if sucesso:
                auth_login(request, autenticado)
                return redirect(proximo or 'core:home')
            messages.error(request, 'RA ou senha inválidos, ou conta inativa.')
        else:
            logger.info(
                'Falha no login de aluno (RA=%s): formulário inválido',
                identificador,
            )
            _registrar_tentativa(
                request,
                identificador,
                False,
                aluno.usuario if aluno else None,
            )
            messages.error(request, 'Verifique o RA e a senha informados.')
    return render(request, 'core/aluno_login.html', {'form': form, 'next': proximo})


def prof_login(request):
    form = LoginProfessorForm(request.POST or None)
    if request.method == 'POST':
        identificador = request.POST.get('usuario', '')
        usuario_scope, tipo = _usuario_e_tipo_staff(identificador)
        if form.is_valid():
            identificador = form.cleaned_data['usuario']
            usuario_scope, tipo = _usuario_e_tipo_staff(identificador)
            auth_user = usuario_scope.auth_user if usuario_scope and usuario_scope.auth_user_id else None
            motivos_falha = []
            if usuario_scope is None:
                motivos_falha.append(
                    'Professor/Gestão não encontrado pelo registro funcional ou e-mail'
                )
            if usuario_scope and auth_user is None:
                motivos_falha.append('Usuario sem auth_user')
            if usuario_scope and (
                tipo is None or not _tipo_corresponde(usuario_scope, tipo)
            ):
                motivos_falha.append('tipo_usuario diferente do esperado')
            if usuario_scope and usuario_scope.status is not STATUS_ATIVO:
                motivos_falha.append('status inativo')
            if auth_user and not auth_user.is_active:
                motivos_falha.append('User.is_active falso')
            senha_correta = bool(
                auth_user and auth_user.check_password(form.cleaned_data['senha'])
            )
            if auth_user and not senha_correta:
                motivos_falha.append('senha incorreta')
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
            if not sucesso and not motivos_falha:
                motivos_falha.append(
                    'autenticação Django não retornou o auth_user vinculado'
                )
            if not sucesso:
                for motivo in motivos_falha:
                    logger.info(
                        'Falha no login de professor/gestão (identificador=%s): %s',
                        identificador,
                        motivo,
                    )
            _registrar_tentativa(request, identificador, sucesso, usuario_scope)
            if sucesso:
                auth_login(request, autenticado)
                return redirect('core:prof_home')
            messages.error(request, 'Registro funcional/e-mail ou senha inválidos, ou conta inativa.')
        else:
            logger.info(
                'Falha no login de professor/gestão (identificador=%s): formulário inválido',
                identificador,
            )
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
    usuario = request.user.usuario_scope
    professor = Professor.objects.filter(usuario=usuario).first()
    if professor is None:
        return render(
            request,
            'core/prof_home.html',
            {
                'nome': usuario.nome,
                'registro_funcional': '',
                'total_turmas': 0,
                'aulas_abertas_hoje': 0,
                'aula_aberta': None,
            },
        )
    aulas_abertas = TokenChamada.objects.filter(
        professor=professor,
        ativo=True,
        expira_em__gt=timezone.now(),
        aula__data_aula=timezone.localdate(),
        aula__alocacao__professor=professor,
    ).select_related(
        'aula__alocacao__turma',
        'aula__alocacao__disciplina',
    ).order_by('-gerado_em')
    return render(
        request,
        'core/prof_home.html',
        {
            'nome': request.user.usuario_scope.nome,
            'registro_funcional': professor.registro_funcional,
            'total_turmas': Turma.objects.filter(
                alocacao_professor_set__professor=professor,
            ).distinct().count(),
            'aulas_abertas_hoje': aulas_abertas.count(),
            'aula_aberta': aulas_abertas.first(),
        },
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
    return _dados_localizacao(request, permitir_limite=True) is not None


def _dados_localizacao(request, permitir_limite=False):
    dados = request.session.get(LOCALIZACAO_SESSAO)
    if not isinstance(dados, dict):
        return None
    data_confirmacao = dados.get('confirmada_em')
    if not isinstance(data_confirmacao, str):
        return None
    confirmada_em = parse_datetime(data_confirmacao)
    if confirmada_em is None:
        return None
    if timezone.is_naive(confirmada_em):
        confirmada_em = timezone.make_aware(confirmada_em)
    idade = timezone.now() - confirmada_em
    limite = timedelta(minutes=VALIDADE_LOCALIZACAO_MINUTOS)
    dentro_do_prazo = (
        timedelta(0) <= idade <= limite
        if permitir_limite
        else timedelta(0) <= idade < limite
    )
    try:
        latitude = float(dados['latitude'])
        longitude = float(dados['longitude'])
    except (KeyError, TypeError, ValueError):
        return None
    if (
        not dentro_do_prazo
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
    ):
        return None
    return {'latitude': latitude, 'longitude': longitude}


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
    form = {'nome': request.user.usuario_scope.nome, 'token': request.GET.get('token', '').strip().upper()}
    if request.method == 'POST':
        nome_informado = request.POST.get('nome', '').strip()
        token_informado = request.POST.get('token', '').strip().upper()
        aluno = Aluno.objects.select_related('usuario').get(usuario=request.user.usuario_scope)
        if _normalizar_nome(nome_informado) != _normalizar_nome(aluno.usuario.nome):
            messages.error(request, 'O nome informado não corresponde ao cadastro.')
            form = {'nome': nome_informado, 'token': token_informado}
            return render(request, 'core/token.html', {'form': form})

        agora = timezone.now()
        hoje = timezone.localdate()
        chamadas = TokenChamada.objects.select_related(
            'aula__alocacao__turma',
            'aula__alocacao__professor',
        ).filter(
            ativo=True,
            expira_em__gt=agora,
            gerado_em__gte=agora - timedelta(minutes=VALIDADE_TOKEN_MINUTOS),
            gerado_em__lte=agora,
            aula__data_aula=hoje,
            aula__alocacao__turma__matricula_set__aluno=aluno,
            professor_id=F('aula__alocacao__professor_id'),
        ).distinct()
        chamada = next(
            (registro for registro in chamadas if token_corresponde(registro, token_informado)),
            None,
        )
        if chamada is None:
            messages.error(request, 'Token inválido, expirado ou não pertence a uma aula da sua turma.')
            form = {'nome': nome_informado, 'token': token_informado}
            return render(request, 'core/token.html', {'form': form})

        localizacao = _dados_localizacao(request)
        if localizacao is None:
            messages.error(request, 'Confirme sua localização novamente antes de registrar presença.')
            form = {'nome': nome_informado, 'token': token_informado}
            return render(request, 'core/token.html', {'form': form})

        aula = chamada.aula
        if aula.latitude is not None and aula.longitude is not None:
            distancia = distancia_haversine_metros(
                localizacao['latitude'],
                localizacao['longitude'],
                aula.latitude,
                aula.longitude,
            )
            if distancia > aula.raio_metros:
                messages.error(request, 'Você está fora do raio permitido para esta aula.')
                form = {'nome': nome_informado, 'token': token_informado}
                return render(request, 'core/token.html', {'form': form})

        if Presenca.objects.filter(aula=aula, aluno=aluno).exists():
            messages.error(request, 'Sua presença nesta aula já foi registrada.')
            form = {'nome': nome_informado, 'token': token_informado}
            return render(request, 'core/token.html', {'form': form})

        status = (
            STATUS_PRESENCA_ATRASO
            if agora > chamada.gerado_em + timedelta(minutes=TOLERANCIA_ATRASO_MINUTOS)
            else STATUS_PRESENCA_PRESENTE
        )
        try:
            with transaction.atomic():
                Presenca.objects.create(
                    aula=aula,
                    aluno=aluno,
                    status=status,
                    registrada_em=agora,
                    metodo=METODO_PRESENCA_QR,
                    latitude=localizacao['latitude'],
                    longitude=localizacao['longitude'],
                )
        except IntegrityError:
            messages.error(request, 'Sua presença nesta aula já foi registrada.')
            form = {'nome': nome_informado, 'token': token_informado}
            return render(request, 'core/token.html', {'form': form})
        return redirect('core:presenca_ok')

    return render(request, 'core/token.html', {'form': form})


def _normalizar_nome(nome):
    normalizado = unicodedata.normalize('NFKD', nome)
    sem_acentos = ''.join(
        caractere for caractere in normalizado
        if not unicodedata.combining(caractere)
    )
    return ' '.join(sem_acentos.casefold().split())


@aluno_required
def presenca_ok(request):
    return render(request, 'core/presenca_ok.html')


@professor_required
def turmas(request):
    professor = get_object_or_404(Professor, usuario=request.user.usuario_scope)
    turnos = Turno.objects.filter(
        turma_set__alocacao_professor_set__professor=professor
    ).distinct().order_by('nome')
    grupos = [
        {
            'nome': turno.nome,
            'turmas': Turma.objects.filter(
                turno=turno,
                alocacao_professor_set__professor=professor,
            ).distinct().order_by('nome'),
        }
        for turno in turnos
    ]
    return render(request, 'core/turmas.html', {'grupos': grupos})


def _turma_do_professor(turma_id, professor):
    turma = get_object_or_404(
        Turma.objects.select_related('turno'),
        pk=turma_id,
    )
    if not AlocacaoProfessor.objects.filter(
        turma_id=turma.pk,
        professor=professor,
    ).exists():
        raise Http404
    return turma


def _aula_contexto(aula, aberta=True):
    aula.turma = aula.alocacao.turma
    aula.disciplina = aula.alocacao.disciplina
    aula.turma_id = aula.alocacao.turma_id
    aula.data = aula.data_aula
    aula.numero = 1
    aula.aberta = aberta
    aula.tem_localizacao = aula.latitude is not None and aula.longitude is not None
    return aula


@professor_required
def lista(request, turma_id):
    professor = get_object_or_404(Professor, usuario=request.user.usuario_scope)
    turma = _turma_do_professor(turma_id, professor)
    agora = timezone.now()
    chamada = TokenChamada.objects.filter(
        professor=professor,
        ativo=True,
        expira_em__gt=agora,
        aula__data_aula=timezone.localdate(),
        aula__alocacao__turma=turma,
        aula__alocacao__professor=professor,
    ).select_related('aula__alocacao__disciplina', 'aula__alocacao__turma').order_by(
        '-gerado_em'
    ).first()

    if chamada is not None:
        aula = _aula_contexto(chamada.aula)
    else:
        aula = Aula.objects.filter(
            alocacao__professor=professor,
            alocacao__turma=turma,
            data_aula=timezone.localdate(),
        ).select_related('alocacao__disciplina', 'alocacao__turma').order_by(
            '-hora_inicio',
            '-pk',
        ).first()
        if aula is not None:
            aula = _aula_contexto(aula, aberta=False)

    if aula is None:
        return render(
            request,
            'core/lista.html',
            {
                'turma': turma,
                'hoje': timezone.localdate(),
                'aula': None,
                'linhas': [],
                'stats': {
                    'alunos': 0,
                    'presentes': 0,
                    'atrasos': 0,
                    'faltas': 0,
                    'pendentes': 0,
                },
            },
        )

    matriculas = Matricula.objects.filter(turma=turma).select_related('aluno__usuario').order_by(
        'aluno__usuario__nome'
    )
    presencas = {
        presenca.aluno_id: presenca
        for presenca in Presenca.objects.filter(aula=aula)
    }
    linhas = []
    stats = {
        'alunos': matriculas.count(),
        'presentes': 0,
        'atrasos': 0,
        'faltas': 0,
        'pendentes': 0,
    }
    for matricula in matriculas:
        presenca = presencas.get(matricula.aluno_id)
        if presenca is None:
            cor, rotulo = 'y', 'Pendente'
            stats['pendentes'] += 1
        elif presenca.status == STATUS_PRESENCA_PRESENTE:
            cor, rotulo = 'g', 'Presente'
            stats['presentes'] += 1
        elif presenca.status == STATUS_PRESENCA_ATRASO:
            cor, rotulo = 'y', 'Atraso'
            stats['atrasos'] += 1
        else:
            cor, rotulo = 'r', 'Falta'
            stats['faltas'] += 1
        linhas.append(
            {
                'aluno': matricula.aluno,
                'cor': cor,
                'rotulo': rotulo,
                'status': presenca.status if presenca else '',
            }
        )

    return render(
        request,
        'core/lista.html',
        {
            'turma': turma,
            'aula': aula,
            'linhas': linhas,
            'stats': stats,
        },
    )


@professor_required
@require_POST
def presenca_manual(request, aula_id, aluno_id):
    professor = get_object_or_404(Professor, usuario=request.user.usuario_scope)
    aula = get_object_or_404(
        Aula.objects.select_related('alocacao__turma'),
        pk=aula_id,
        data_aula=timezone.localdate(),
        alocacao__professor=professor,
    )
    aluno = get_object_or_404(
        Aluno.objects.select_related('usuario'),
        pk=aluno_id,
        matricula_set__turma_id=aula.alocacao.turma_id,
    )
    rotulos = {
        STATUS_PRESENCA_PRESENTE: 'presente',
        STATUS_PRESENCA_ATRASO: 'atraso',
        STATUS_PRESENCA_FALTA: 'falta',
    }
    status = request.POST.get('status')
    if status not in rotulos:
        messages.error(request, 'Selecione um status válido para a presença.')
    else:
        Presenca.objects.update_or_create(
            aula=aula,
            aluno=aluno,
            defaults={
                'status': status,
                'registrada_em': timezone.now(),
                'metodo': METODO_PRESENCA_MANUAL,
            },
        )
        messages.success(
            request,
            f'Presença de {aluno.usuario.nome} atualizada para {rotulos[status]}.',
        )
    return redirect('core:lista', turma_id=aula.alocacao.turma_id)


@professor_required
def aula_nova(request, turma_id):
    professor = get_object_or_404(Professor, usuario=request.user.usuario_scope)
    turma = _turma_do_professor(turma_id, professor)
    disciplinas = AlocacaoProfessor.objects.filter(
        professor=professor,
        turma=turma,
    ).select_related('disciplina').values_list('disciplina_id', flat=True).distinct()
    form = AulaNovaForm(request.POST or None, disciplinas=disciplinas)
    if request.method == 'POST' and form.is_valid():
        inicio = timezone.localtime().time().replace(second=0, microsecond=0)
        fim_datetime = datetime.combine(timezone.localdate(), inicio) + timedelta(minutes=50)
        alocacao = AlocacaoProfessor.objects.filter(
            professor=professor,
            turma=turma,
            disciplina=form.cleaned_data['disciplina'],
        ).order_by('-periodo__data_inicio', '-pk').first()
        if alocacao is None:
            raise Http404
        with transaction.atomic():
            aula = Aula.objects.create(
                alocacao=alocacao,
                data_aula=timezone.localdate(),
                hora_inicio=inicio,
                hora_fim=fim_datetime.time(),
                conteudo='Aula',
                latitude=form.cleaned_data['latitude'],
                longitude=form.cleaned_data['longitude'],
                raio_metros=form.cleaned_data['raio_metros'],
            )
            chamada, _ = criar_token_chamada(aula, professor)
        return redirect('core:aula_qr', aula_id=aula.pk)
    return render(
        request,
        'core/aula_nova.html',
        {'turma': turma, 'form': form},
    )


@professor_required
def aula_qr(request, aula_id):
    professor = get_object_or_404(Professor, usuario=request.user.usuario_scope)
    chamada = get_object_or_404(
        TokenChamada.objects.select_related(
            'aula__alocacao__turma',
            'aula__alocacao__disciplina',
        ),
        aula_id=aula_id,
        professor=professor,
        ativo=True,
    )
    token = token_para_exibicao(chamada)
    aula = _aula_contexto(chamada.aula)
    url_token = request.build_absolute_uri(
        f'{reverse("core:token")}?token={token}'
    )
    qr = qrcode.QRCode(box_size=6, border=2)
    qr.add_data(url_token)
    qr.make(fit=True)
    imagem = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
    buffer = BytesIO()
    imagem.save(buffer)
    svg = mark_safe(buffer.getvalue().decode('utf-8'))
    return render(
        request,
        'core/aula_qr.html',
        {'aula': aula, 'token': token, 'svg': svg},
    )


@professor_required
@require_POST
def aula_encerrar(request, aula_id):
    professor = get_object_or_404(Professor, usuario=request.user.usuario_scope)
    chamada = get_object_or_404(
        TokenChamada.objects.select_related('aula__alocacao__turma'),
        aula_id=aula_id,
        professor=professor,
        ativo=True,
    )
    with transaction.atomic():
        chamada.ativo = False
        chamada.save(update_fields=['ativo'])
        matriculas = Matricula.objects.filter(
            turma=chamada.aula.alocacao.turma
        ).select_related('aluno')
        agora = timezone.now()
        for matricula in matriculas:
            Presenca.objects.get_or_create(
                aula=chamada.aula,
                aluno=matricula.aluno,
                defaults={
                    'status': STATUS_PRESENCA_FALTA,
                    'registrada_em': agora,
                    'metodo': METODO_PRESENCA_MANUAL,
                },
            )
    messages.success(request, 'Aula encerrada.')
    return redirect('core:lista', turma_id=chamada.aula.alocacao.turma_id)


@professor_required
def perfil(request, aluno_id):
    professor = get_object_or_404(Professor, usuario=request.user.usuario_scope)
    aluno = get_object_or_404(
        Aluno.objects.select_related('usuario'),
        pk=aluno_id,
        matricula_set__turma__alocacao_professor_set__professor=professor,
    )
    turma = Matricula.objects.filter(
        aluno=aluno,
        turma__alocacao_professor_set__professor=professor,
    ).select_related('turma').order_by('turma_id').first().turma
    aluno.nome = aluno.usuario.nome
    aluno.iniciais = _iniciais(aluno.nome)
    aluno.turma = turma
    presencas = Presenca.objects.filter(aluno=aluno).select_related(
        'aula__alocacao__disciplina'
    ).order_by('-aula__data_aula', '-aula__hora_inicio')
    todas = list(presencas)
    comparecimentos = sum(
        presenca.status in (STATUS_PRESENCA_PRESENTE, STATUS_PRESENCA_ATRASO)
        for presenca in todas
    )
    total = len(todas)
    for presenca in todas:
        presenca.cor = {
            STATUS_PRESENCA_PRESENTE: 'g',
            STATUS_PRESENCA_ATRASO: 'y',
            STATUS_PRESENCA_FALTA: 'r',
        }.get(presenca.status, 'y')
        presenca.aula.data = presenca.aula.data_aula
        presenca.aula.numero = 1
        presenca.aula.disciplina = presenca.aula.alocacao.disciplina
    geral = {
        'percentual': round(comparecimentos * 100 / total) if total else 0,
        'presencas': sum(p.status == STATUS_PRESENCA_PRESENTE for p in todas),
        'atrasos': sum(p.status == STATUS_PRESENCA_ATRASO for p in todas),
        'faltas': sum(p.status == STATUS_PRESENCA_FALTA for p in todas),
    }
    return render(
        request,
        'core/perfil.html',
        {
            'aluno': aluno,
            'geral': geral,
            'historico': todas[:8],
            'voltar_turma': turma.pk,
        },
    )
