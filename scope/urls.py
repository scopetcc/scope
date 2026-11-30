from django.urls import path

from . import views


app_name = 'core'

urlpatterns = [
    path('', views.splash, name='splash'),
    path('login/', views.login, name='login'),
    path('aluno/login/', views.aluno_login, name='aluno_login'),
    path('professor/login/', views.prof_login, name='prof_login'),
    path('cadastro/', views.cadastro, name='cadastro'),
    path('sair/', views.sair, name='sair'),
    path('aluno/', views.home, name='home'),
    path('professor/', views.prof_home, name='prof_home'),
]
