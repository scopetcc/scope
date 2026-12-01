from django import forms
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

    def __init__(self, *args, disciplinas, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['disciplina'].queryset = Disciplina.objects.filter(
            pk__in=disciplinas
        ).order_by('nome')
