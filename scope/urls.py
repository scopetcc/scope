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
    path('aluno/frequencia/', views.freq, name='freq'),
    path('aluno/avisos/', views.avisos, name='avisos'),
    path('configuracoes/', views.config, name='config'),
    path('sobre/', views.sobre, name='sobre'),
    path('politica/', views.politica, name='politica'),
    path('termo/', views.termo, name='termo'),
    path('aluno/localizacao/', views.loc, name='loc'),
    path('aluno/localizacao/confirmada/', views.locok, name='locok'),
    path('aluno/chat/', views.chat, name='chat'),
    path('aluno/chat/api/', views.chat_api, name='chat_api'),
    path('aluno/presenca/qr/', views.qr, name='qr'),
    path('aluno/presenca/token/', views.token, name='token'),
]
