from django.shortcuts import get_object_or_404, render

from .models import Matricula, Turma


def turmas(request):
    turmas_ativas = Turma.objects.select_related('turno').filter(status='ATIVO').order_by('nome')

    manha = turmas_ativas.filter(turno__nome__icontains='manhã')
    tarde = turmas_ativas.filter(turno__nome__icontains='tarde')

    return render(request, 'telas/turmas.html', {
        'manha': manha,
        'tarde': tarde,
    })


def alunos_sala(request, turma_id):
    turma = get_object_or_404(Turma.objects.select_related('turno'), pk=turma_id)

    alunos = [
        matricula.aluno
        for matricula in Matricula.objects
        .filter(turma=turma)
        .exclude(status='CANCELADA')
        .select_related('aluno__usuario')
        .order_by('aluno__usuario__nome')
    ]

    return render(request, 'telas/alunos_sala.html', {
        'turma': turma,
        'alunos': alunos,
    })
