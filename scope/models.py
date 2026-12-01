from django.db import models
from django.conf import settings
from django.contrib.postgres.fields import ArrayField  # opcional; não utilizado

# Modelos gerados a partir do DI 2.0 — Plataforma de Controle Escolar
# Revise regras de negócio, nulabilidade e exclusões antes de produção.

class Usuario(models.Model):
    id_usuario = models.BigAutoField(primary_key=True, db_column='id_usuario')
    auth_user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='usuario_scope')
    nome = models.CharField(max_length=120)
    email = models.CharField(max_length=150, unique=True)
    senha_hash = models.TextField()
    telefone = models.CharField(max_length=20)
    tipo_usuario = models.CharField(max_length=20)
    status = models.BooleanField()

    class Meta:
        db_table = 'usuario'

    def __str__(self):
        return f'USUARIO #{self.pk}'

class Aluno(models.Model):
    id_aluno = models.BigAutoField(primary_key=True, db_column='id_aluno')
    usuario = models.OneToOneField('Usuario', on_delete=models.PROTECT, db_column='id_usuario', related_name='aluno_set')
    ra = models.CharField(max_length=30, unique=True)
    cpf = models.CharField(max_length=11, unique=True)
    data_nascimento = models.DateField()
    endereco = models.TextField()

    class Meta:
        db_table = 'aluno'

    def __str__(self):
        return f'ALUNO #{self.pk}'

class Professor(models.Model):
    id_professor = models.BigAutoField(primary_key=True, db_column='id_professor')
    usuario = models.OneToOneField('Usuario', on_delete=models.PROTECT, db_column='id_usuario', related_name='professor_set')
    registro_funcional = models.CharField(max_length=30, unique=True)

    class Meta:
        db_table = 'professor'

    def __str__(self):
        return f'PROFESSOR #{self.pk}'

class Gestao(models.Model):
    id_gestao = models.BigAutoField(primary_key=True, db_column='id_gestao')
    usuario = models.OneToOneField('Usuario', on_delete=models.PROTECT, db_column='id_usuario', related_name='gestao_set')
    cargo = models.ForeignKey('Cargo', on_delete=models.CASCADE, db_column='id_cargo', related_name='gestao_set')

    class Meta:
        db_table = 'gestao'

    def __str__(self):
        return f'GESTAO #{self.pk}'

class Cargo(models.Model):
    id_cargo = models.BigAutoField(primary_key=True, db_column='id_cargo')
    nome_cargo = models.CharField(max_length=80)
    setor = models.CharField(max_length=80)

    class Meta:
        db_table = 'cargo'

    def __str__(self):
        return f'CARGO #{self.pk}'

class Responsavel(models.Model):
    id_responsavel = models.BigAutoField(primary_key=True, db_column='id_responsavel')
    nome = models.CharField(max_length=120)
    cpf = models.CharField(max_length=11, unique=True)
    email = models.CharField(max_length=150)
    telefone = models.CharField(max_length=20)

    class Meta:
        db_table = 'responsavel'

    def __str__(self):
        return f'RESPONSAVEL #{self.pk}'

class AlunoResponsavel(models.Model):
    aluno = models.ForeignKey('Aluno', on_delete=models.PROTECT, db_column='id_aluno', related_name='aluno_responsavel_set')
    responsavel = models.ForeignKey('Responsavel', on_delete=models.CASCADE, db_column='id_responsavel', related_name='aluno_responsavel_set')
    parentesco = models.CharField(max_length=40)
    consentimento_em = models.DateTimeField()

    class Meta:
        db_table = 'aluno_responsavel'
        constraints = [models.UniqueConstraint(fields=['aluno', 'responsavel'], name='uq_aluno_responsavel_rel')]

    def __str__(self):
        return f'ALUNO_RESPONSAVEL #{self.pk}'

class Perfil(models.Model):
    id_perfil = models.BigAutoField(primary_key=True, db_column='id_perfil')
    nome = models.CharField(max_length=50, unique=True)
    descricao = models.TextField()

    class Meta:
        db_table = 'perfil'

    def __str__(self):
        return f'PERFIL #{self.pk}'

class UsuarioPerfil(models.Model):
    usuario = models.ForeignKey('Usuario', on_delete=models.PROTECT, db_column='id_usuario', related_name='usuario_perfil_set')
    perfil = models.ForeignKey('Perfil', on_delete=models.CASCADE, db_column='id_perfil', related_name='usuario_perfil_set')

    class Meta:
        db_table = 'usuario_perfil'
        constraints = [models.UniqueConstraint(fields=['usuario', 'perfil'], name='uq_usuario_perfil_rel')]

    def __str__(self):
        return f'USUARIO_PERFIL #{self.pk}'

class Permissao(models.Model):
    id_permissao = models.BigAutoField(primary_key=True, db_column='id_permissao')
    codigo = models.CharField(max_length=80, unique=True)
    descricao = models.TextField()

    class Meta:
        db_table = 'permissao'

    def __str__(self):
        return f'PERMISSAO #{self.pk}'

class PerfilPermissao(models.Model):
    perfil = models.ForeignKey('Perfil', on_delete=models.CASCADE, db_column='id_perfil', related_name='perfil_permissao_set')
    permissao = models.ForeignKey('Permissao', on_delete=models.CASCADE, db_column='id_permissao', related_name='perfil_permissao_set')

    class Meta:
        db_table = 'perfil_permissao'
        constraints = [models.UniqueConstraint(fields=['perfil', 'permissao'], name='uq_perfil_permissao_rel')]

    def __str__(self):
        return f'PERFIL_PERMISSAO #{self.pk}'

class Sessao(models.Model):
    id_sessao = models.BigAutoField(primary_key=True, db_column='id_sessao')
    usuario = models.ForeignKey('Usuario', on_delete=models.PROTECT, db_column='id_usuario', related_name='sessao_set')
    token_hash = models.TextField()
    dispositivo = models.TextField()
    criada_em = models.DateTimeField()
    expira_em = models.DateTimeField()
    revogada_em = models.DateTimeField()

    class Meta:
        db_table = 'sessao'

    def __str__(self):
        return f'SESSAO #{self.pk}'

class TentativaLogin(models.Model):
    id_tentativa = models.BigAutoField(primary_key=True, db_column='id_tentativa')
    usuario = models.ForeignKey('Usuario', on_delete=models.PROTECT, db_column='id_usuario', related_name='tentativa_login_set', null=True, blank=True)
    identificador = models.CharField(max_length=150)
    ip = models.GenericIPAddressField()
    ocorreu_em = models.DateTimeField()
    sucesso = models.BooleanField()

    class Meta:
        db_table = 'tentativa_login'

    def __str__(self):
        return f'TENTATIVA_LOGIN #{self.pk}'

class Turno(models.Model):
    id_turno = models.BigAutoField(primary_key=True, db_column='id_turno')
    nome = models.CharField(max_length=40)
    horario_inicio = models.TimeField()
    horario_fim = models.TimeField()

    class Meta:
        db_table = 'turno'

    def __str__(self):
        return f'TURNO #{self.pk}'

class Turma(models.Model):
    id_turma = models.BigAutoField(primary_key=True, db_column='id_turma')
    turno = models.ForeignKey('Turno', on_delete=models.CASCADE, db_column='id_turno', related_name='turma_set')
    nome = models.CharField(max_length=50)
    ano_letivo = models.SmallIntegerField()
    capacidade = models.SmallIntegerField()
    status = models.CharField(max_length=20)

    class Meta:
        db_table = 'turma'

    def __str__(self):
        return f'TURMA #{self.pk}'

class Matricula(models.Model):
    id_matricula = models.BigAutoField(primary_key=True, db_column='id_matricula')
    aluno = models.ForeignKey('Aluno', on_delete=models.PROTECT, db_column='id_aluno', related_name='matricula_set')
    turma = models.ForeignKey('Turma', on_delete=models.CASCADE, db_column='id_turma', related_name='matricula_set')
    data_matricula = models.DateField()
    status = models.CharField(max_length=20)

    class Meta:
        db_table = 'matricula'
        constraints = [models.UniqueConstraint(fields=['aluno', 'turma'], name='uq_matricula_aluno_turma')]

    def __str__(self):
        return f'MATRICULA #{self.pk}'

class Disciplina(models.Model):
    id_disciplina = models.BigAutoField(primary_key=True, db_column='id_disciplina')
    nome = models.CharField(max_length=100)
    carga_horaria = models.IntegerField()

    class Meta:
        db_table = 'disciplina'

    def __str__(self):
        return f'DISCIPLINA #{self.pk}'

class Especialidade(models.Model):
    id_especialidade = models.BigAutoField(primary_key=True, db_column='id_especialidade')
    nome_especialidade = models.CharField(max_length=100)

    class Meta:
        db_table = 'especialidade'

    def __str__(self):
        return f'ESPECIALIDADE #{self.pk}'

class ProfessorEspecialidade(models.Model):
    professor = models.ForeignKey('Professor', on_delete=models.PROTECT, db_column='id_professor', related_name='professor_especialidade_set')
    especialidade = models.ForeignKey('Especialidade', on_delete=models.CASCADE, db_column='id_especialidade', related_name='professor_especialidade_set')

    class Meta:
        db_table = 'professor_especialidade'
        constraints = [models.UniqueConstraint(fields=['professor', 'especialidade'], name='uq_professor_especialidade_rel')]

    def __str__(self):
        return f'PROFESSOR_ESPECIALIDADE #{self.pk}'

class PeriodoLetivo(models.Model):
    id_periodo = models.BigAutoField(primary_key=True, db_column='id_periodo')
    nome = models.CharField(max_length=30)
    ano_letivo = models.SmallIntegerField()
    data_inicio = models.DateField()
    data_fim = models.DateField()
    status = models.CharField(max_length=20)

    class Meta:
        db_table = 'periodo_letivo'

    def __str__(self):
        return f'PERIODO_LETIVO #{self.pk}'

class AlocacaoProfessor(models.Model):
    id_alocacao = models.BigAutoField(primary_key=True, db_column='id_alocacao')
    professor = models.ForeignKey('Professor', on_delete=models.PROTECT, db_column='id_professor', related_name='alocacao_professor_set')
    turma = models.ForeignKey('Turma', on_delete=models.CASCADE, db_column='id_turma', related_name='alocacao_professor_set')
    disciplina = models.ForeignKey('Disciplina', on_delete=models.CASCADE, db_column='id_disciplina', related_name='alocacao_professor_set')
    periodo = models.ForeignKey('PeriodoLetivo', on_delete=models.CASCADE, db_column='id_periodo', related_name='alocacao_professor_set')

    class Meta:
        db_table = 'alocacao_professor'

    def __str__(self):
        return f'ALOCACAO_PROFESSOR #{self.pk}'

class Aula(models.Model):
    id_aula = models.BigAutoField(primary_key=True, db_column='id_aula')
    alocacao = models.ForeignKey('AlocacaoProfessor', on_delete=models.CASCADE, db_column='id_alocacao', related_name='aula_set')
    data_aula = models.DateField()
    hora_inicio = models.TimeField()
    hora_fim = models.TimeField()
    conteudo = models.TextField()
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    raio_metros = models.PositiveIntegerField(default=150)

    class Meta:
        db_table = 'aula'

    def __str__(self):
        return f'AULA #{self.pk}'

class Presenca(models.Model):
    id_presenca = models.BigAutoField(primary_key=True, db_column='id_presenca')
    aula = models.ForeignKey('Aula', on_delete=models.CASCADE, db_column='id_aula', related_name='presenca_set')
    aluno = models.ForeignKey('Aluno', on_delete=models.PROTECT, db_column='id_aluno', related_name='presenca_set')
    status = models.CharField(max_length=12)
    registrada_em = models.DateTimeField()
    metodo = models.CharField(max_length=20)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)

    class Meta:
        db_table = 'presenca'
        constraints = [models.UniqueConstraint(fields=['aula', 'aluno'], name='uq_presenca_aula_aluno')]

    def __str__(self):
        return f'PRESENCA #{self.pk}'

class Frequencia(models.Model):
    id_frequencia = models.BigAutoField(primary_key=True, db_column='id_frequencia')
    aluno = models.ForeignKey('Aluno', on_delete=models.PROTECT, db_column='id_aluno', related_name='frequencia_set')
    disciplina = models.ForeignKey('Disciplina', on_delete=models.CASCADE, db_column='id_disciplina', related_name='frequencia_set')
    periodo = models.ForeignKey('PeriodoLetivo', on_delete=models.CASCADE, db_column='id_periodo', related_name='frequencia_set')
    percentual = models.DecimalField(max_digits=5, decimal_places=2)
    faltas = models.IntegerField()

    class Meta:
        db_table = 'frequencia'
        constraints = [models.UniqueConstraint(fields=['aluno', 'disciplina', 'periodo'], name='uq_frequencia_aluno_disc_periodo')]

    def __str__(self):
        return f'FREQUENCIA #{self.pk}'

class TokenChamada(models.Model):
    id_token = models.BigAutoField(primary_key=True, db_column='id_token')
    aula = models.ForeignKey('Aula', on_delete=models.CASCADE, db_column='id_aula', related_name='token_chamada_set')
    professor = models.ForeignKey('Professor', on_delete=models.PROTECT, db_column='id_professor', related_name='token_chamada_set')
    token_hash = models.TextField()
    gerado_em = models.DateTimeField()
    expira_em = models.DateTimeField()
    ativo = models.BooleanField()

    class Meta:
        db_table = 'token_chamada'

    def __str__(self):
        return f'TOKEN_CHAMADA #{self.pk}'

class JustificativaFalta(models.Model):
    id_justificativa = models.BigAutoField(primary_key=True, db_column='id_justificativa')
    presenca = models.OneToOneField('Presenca', on_delete=models.CASCADE, db_column='id_presenca', related_name='justificativa_falta_set')
    descricao = models.TextField()
    arquivo_url = models.TextField()
    status = models.CharField(max_length=20)
    analisado_por = models.ForeignKey('Usuario', on_delete=models.PROTECT, db_column='analisado_por', related_name='justificativas_analisadas')

    class Meta:
        db_table = 'justificativa_falta'

    def __str__(self):
        return f'JUSTIFICATIVA_FALTA #{self.pk}'

class Avaliacao(models.Model):
    id_avaliacao = models.BigAutoField(primary_key=True, db_column='id_avaliacao')
    alocacao = models.ForeignKey('AlocacaoProfessor', on_delete=models.CASCADE, db_column='id_alocacao', related_name='avaliacao_set')
    periodo = models.ForeignKey('PeriodoLetivo', on_delete=models.CASCADE, db_column='id_periodo', related_name='avaliacao_set')
    titulo = models.CharField(max_length=120)
    tipo = models.CharField(max_length=30)
    valor_maximo = models.DecimalField(max_digits=6, decimal_places=2)
    data_avaliacao = models.DateField()

    class Meta:
        db_table = 'avaliacao'

    def __str__(self):
        return f'AVALIACAO #{self.pk}'

class Nota(models.Model):
    id_nota = models.BigAutoField(primary_key=True, db_column='id_nota')
    avaliacao = models.ForeignKey('Avaliacao', on_delete=models.CASCADE, db_column='id_avaliacao', related_name='nota_set')
    aluno = models.ForeignKey('Aluno', on_delete=models.PROTECT, db_column='id_aluno', related_name='nota_set')
    nota = models.DecimalField(max_digits=6, decimal_places=2)
    lancada_em = models.DateTimeField()

    class Meta:
        db_table = 'nota'
        constraints = [models.UniqueConstraint(fields=['avaliacao', 'aluno'], name='uq_nota_avaliacao_aluno')]

    def __str__(self):
        return f'NOTA #{self.pk}'

class Aviso(models.Model):
    id_aviso = models.BigAutoField(primary_key=True, db_column='id_aviso')
    gestao = models.ForeignKey('Gestao', on_delete=models.PROTECT, db_column='id_gestao', related_name='aviso_set')
    titulo = models.CharField(max_length=150)
    descricao = models.TextField()
    publicado_em = models.DateTimeField()

    class Meta:
        db_table = 'aviso'

    def __str__(self):
        return f'AVISO #{self.pk}'

class Advertencia(models.Model):
    id_advertencia = models.BigAutoField(primary_key=True, db_column='id_advertencia')
    aluno = models.ForeignKey('Aluno', on_delete=models.PROTECT, db_column='id_aluno', related_name='advertencia_set')
    gestao = models.ForeignKey('Gestao', on_delete=models.PROTECT, db_column='id_gestao', related_name='advertencia_set')
    motivo = models.TextField()
    data = models.DateField()
    gravidade = models.CharField(max_length=20)

    class Meta:
        db_table = 'advertencia'

    def __str__(self):
        return f'ADVERTENCIA #{self.pk}'

class DocumentoEmitido(models.Model):
    id_documento = models.BigAutoField(primary_key=True, db_column='id_documento')
    aluno = models.ForeignKey('Aluno', on_delete=models.PROTECT, db_column='id_aluno', related_name='documento_emitido_set')
    usuario = models.ForeignKey('Usuario', on_delete=models.PROTECT, db_column='id_usuario', related_name='documento_emitido_set')
    tipo_documento = models.CharField(max_length=60)
    codigo_verificacao = models.CharField(max_length=100, unique=True)
    emitido_em = models.DateTimeField()
    arquivo_url = models.TextField()

    class Meta:
        db_table = 'documento_emitido'

    def __str__(self):
        return f'DOCUMENTO_EMITIDO #{self.pk}'

class LogAuditoria(models.Model):
    id_log = models.BigAutoField(primary_key=True, db_column='id_log')
    usuario = models.ForeignKey('Usuario', on_delete=models.PROTECT, db_column='id_usuario', related_name='log_auditoria_set')
    acao = models.CharField(max_length=80)
    entidade = models.CharField(max_length=80)
    registro_id = models.CharField(max_length=80)
    ip = models.GenericIPAddressField()
    data_hora = models.DateTimeField()
    valor_anterior = models.JSONField()
    valor_novo = models.JSONField()
    hash_registro = models.TextField()

    class Meta:
        db_table = 'log_auditoria'

    def __str__(self):
        return f'LOG_AUDITORIA #{self.pk}'
