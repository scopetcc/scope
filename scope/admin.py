from django.contrib import admin
from django.apps import apps


class ScopeModelAdmin(admin.ModelAdmin):
    def get_list_display(self, request):
        primary_key = self.model._meta.pk.name
        identifiers = (
            'nome', 'nome_cargo', 'nome_especialidade', 'ra', 'email',
            'registro_funcional', 'codigo', 'titulo', 'identificador',
            'data_aula', 'status', 'acao', 'entidade',
        )
        field_names = {field.name for field in self.model._meta.concrete_fields}
        identifier = next((name for name in identifiers if name in field_names), None)

        if identifier and identifier != primary_key:
            return primary_key, identifier
        return (primary_key,)


admin.site.register(apps.get_app_config('scope').get_models(), ScopeModelAdmin)
