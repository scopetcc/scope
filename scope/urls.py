from django.urls import path

from . import views

app_name = 'core'

urlpatterns = [
    path('turmas/', views.turmas, name='turmas'),
    path('turmas/<int:turma_id>/alunos/', views.alunos_sala, name='alunos_sala'),
]
