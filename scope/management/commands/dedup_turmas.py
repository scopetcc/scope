from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Count

from scope.models import AlocacaoProfessor, Avaliacao, Aula, Matricula, Turma


class Command(BaseCommand):
    help = 'Lista turmas duplicadas; use --apply para mesclá-las.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--apply',
            action='store_true',
            help='Mescla as turmas duplicadas em vez de apenas listá-las.',
        )

    def handle(self, *args, **options):
        grupos = list(
            Turma.objects.values('nome', 'turno_id', 'ano_letivo')
            .annotate(quantidade=Count('pk'))
            .filter(quantidade__gt=1)
            .order_by('nome', 'turno_id', 'ano_letivo')
        )
        if not grupos:
            self.stdout.write(self.style.SUCCESS('Nenhuma turma duplicada encontrada.'))
            return

        self._listar(grupos)
        if not options['apply']:
            self.stdout.write(
                'Nenhuma alteração foi feita. Use --apply para mesclar as turmas.'
            )
            return

        removidas = 0
        with transaction.atomic():
            for grupo in grupos:
                turmas = list(
                    Turma.objects.select_for_update()
                    .filter(
                        nome=grupo['nome'],
                        turno_id=grupo['turno_id'],
                        ano_letivo=grupo['ano_letivo'],
                    )
                    .order_by('pk')
                )
                if len(turmas) < 2:
                    continue

                principal = turmas[0]
                for duplicada in turmas[1:]:
                    self._mover_matriculas(principal, duplicada)
                    AlocacaoProfessor.objects.filter(turma=duplicada).update(
                        turma=principal
                    )
                    self._consolidar_alocacoes(principal)

                    if (
                        Matricula.objects.filter(turma=duplicada).exists()
                        or AlocacaoProfessor.objects.filter(turma=duplicada).exists()
                        or Aula.objects.filter(alocacao__turma=duplicada).exists()
                    ):
                        raise CommandError(
                            f'A turma #{duplicada.pk} ainda possui registros vinculados.'
                        )
                    duplicada.delete()
                    removidas += 1

        self.stdout.write(
            self.style.SUCCESS(f'Mesclagem concluída. Turmas removidas: {removidas}.')
        )

    def _listar(self, grupos):
        self.stdout.write('Turmas duplicadas (mesmo nome, turno e ano):')
        self.stdout.write(
            'ID | Turma | Turno | Ano | Matrículas | Alocações | Aulas'
        )
        for grupo in grupos:
            turmas = Turma.objects.filter(
                nome=grupo['nome'],
                turno_id=grupo['turno_id'],
                ano_letivo=grupo['ano_letivo'],
            ).select_related('turno').order_by('pk')
            for turma in turmas:
                matriculas = Matricula.objects.filter(turma=turma).count()
                alocacoes = AlocacaoProfessor.objects.filter(turma=turma).count()
                aulas = Aula.objects.filter(alocacao__turma=turma).count()
                self.stdout.write(
                    f'{turma.pk} | {turma.nome} | {turma.turno.nome} | '
                    f'{turma.ano_letivo} | {matriculas} | {alocacoes} | {aulas}'
                )

    def _mover_matriculas(self, principal, duplicada):
        matriculas = Matricula.objects.filter(turma=duplicada).order_by('pk')
        for matricula in matriculas:
            existente = Matricula.objects.filter(
                aluno_id=matricula.aluno_id,
                turma=principal,
            ).first()
            if existente:
                if (
                    existente.status != matricula.status
                    or existente.data_matricula != matricula.data_matricula
                ):
                    self.stdout.write(
                        self.style.WARNING(
                            f'Matrícula duplicada do aluno #{matricula.aluno_id}: '
                            f'mantidos os dados da turma principal #{principal.pk}.'
                        )
                    )
                matricula.delete()
            else:
                matricula.turma = principal
                matricula.save(update_fields=['turma'])

    def _consolidar_alocacoes(self, turma):
        mantidas = {}
        alocacoes = AlocacaoProfessor.objects.filter(turma=turma).order_by('pk')
        for alocacao in alocacoes:
            chave = (
                alocacao.professor_id,
                alocacao.disciplina_id,
                alocacao.periodo_id,
            )
            principal = mantidas.get(chave)
            if principal is None:
                mantidas[chave] = alocacao
                continue

            Aula.objects.filter(alocacao=alocacao).update(alocacao=principal)
            Avaliacao.objects.filter(alocacao=alocacao).update(alocacao=principal)
            alocacao.delete()
