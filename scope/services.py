import hashlib
import hmac
import re
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .constants import TOKEN_TAMANHO
from .models import TokenChamada


_TOKEN_ALFABETO = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'
_TOKEN_PADRAO = re.compile(r'^[0-9A-Z]{6}$')


def _digest_hmac(aula_id, gerado_em):
    mensagem = f'{aula_id}:{gerado_em.isoformat()}'.encode('utf-8')
    return hmac.new(
        settings.SECRET_KEY.encode('utf-8'),
        mensagem,
        hashlib.sha256,
    ).digest()


def _base36_token(digest):
    numero = int.from_bytes(digest, 'big') % (36 ** TOKEN_TAMANHO)
    caracteres = []
    for _ in range(TOKEN_TAMANHO):
        numero, resto = divmod(numero, 36)
        caracteres.append(_TOKEN_ALFABETO[resto])
    return ''.join(reversed(caracteres))


def gerar_token(aula_id, gerado_em):
    return _base36_token(_digest_hmac(aula_id, gerado_em))


def hash_token(token):
    return hashlib.sha256(token.strip().upper().encode('ascii')).hexdigest()


def token_corresponde(chamada, token_digitado):
    candidato = token_digitado.strip().upper()
    if not _TOKEN_PADRAO.fullmatch(candidato):
        return False

    hash_digitado = hash_token(candidato)
    hash_esperado = hash_token(gerar_token(chamada.aula_id, chamada.gerado_em))
    return (
        hmac.compare_digest(chamada.token_hash, hash_digitado)
        and hmac.compare_digest(chamada.token_hash, hash_esperado)
    )


def token_para_exibicao(chamada):
    token = gerar_token(chamada.aula_id, chamada.gerado_em)
    if not hmac.compare_digest(chamada.token_hash, hash_token(token)):
        raise ValueError('O hash do token da chamada não corresponde aos dados da aula.')
    return token


def criar_token_chamada(aula, professor):
    gerado_em = timezone.now()
    token = gerar_token(aula.pk, gerado_em)
    chamada = TokenChamada.objects.create(
        aula=aula,
        professor=professor,
        token_hash=hash_token(token),
        gerado_em=gerado_em,
        expira_em=gerado_em + timedelta(minutes=50),
        ativo=True,
    )
    return chamada, token
