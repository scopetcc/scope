import math

from django import forms

from .constants import RAIO_PADRAO_METROS
from .models import Disciplina


class LoginAlunoForm(forms.Form):
    ra = forms.RegexField(
        regex=r'^\d{6,14}[0-9xX]?$',
        max_length=15,
        error_messages={'invalid': 'Digite um RA válido.'},
    )
    senha = forms.CharField(min_length=6, widget=forms.PasswordInput)


class LoginProfessorForm(forms.Form):
    usuario = forms.CharField(max_length=150)
    senha = forms.CharField(min_length=6, widget=forms.PasswordInput)


class CadastroAlunoForm(forms.Form):
    ra = forms.RegexField(
        regex=r'^\d{6,14}[0-9xX]?$',
        max_length=15,
        error_messages={'invalid': 'Digite um RA válido.'},
    )
    senha = forms.CharField(min_length=6, widget=forms.PasswordInput)
    confirmar = forms.CharField(min_length=6, widget=forms.PasswordInput)

    def clean(self):
        dados = super().clean()
        senha = dados.get('senha')
        confirmar = dados.get('confirmar')
        if senha and confirmar and senha != confirmar:
            self.add_error('confirmar', 'A confirmação da senha não confere.')
        return dados


class AulaNovaForm(forms.Form):
    disciplina = forms.ModelChoiceField(
        queryset=Disciplina.objects.none(),
        empty_label='Disciplina',
    )
    latitude = forms.FloatField(
        required=False,
        min_value=-90,
        max_value=90,
        widget=forms.HiddenInput,
    )
    longitude = forms.FloatField(
        required=False,
        min_value=-180,
        max_value=180,
        widget=forms.HiddenInput,
    )
    raio_metros = forms.IntegerField(
        min_value=1,
        max_value=2147483647,
        initial=RAIO_PADRAO_METROS,
    )

    def __init__(self, *args, disciplinas, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['disciplina'].queryset = Disciplina.objects.filter(
            pk__in=disciplinas
        ).order_by('nome')

    def clean(self):
        dados = super().clean()
        latitude = dados.get('latitude')
        longitude = dados.get('longitude')

        for campo, valor in (('latitude', latitude), ('longitude', longitude)):
            if valor is not None and not math.isfinite(valor):
                self.add_error(campo, 'Informe uma coordenada válida.')

        if (
            (latitude is None) != (longitude is None)
            and not self.has_error('latitude')
            and not self.has_error('longitude')
        ):
            self.add_error('latitude', 'Informe latitude e longitude juntas.')
            self.add_error('longitude', 'Informe latitude e longitude juntas.')
        return dados
