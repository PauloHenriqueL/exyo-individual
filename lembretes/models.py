"""O registro de que um lembrete já saiu — a prova de idempotência do cron."""

from django.db import models

from core.models import ModeloDoPsicologo


class LembreteEnviado(ModeloDoPsicologo):
    """Um lembrete que já foi enviado (ou simulado), para o cron não repetir.

    `assunto` é a chave do envio único: `agenda_do_dia:2026-12-01`,
    `pendencias:2026-12-01`, `sessao:12:34:202612011400` (sessão, paciente e
    horário), `pagamento:56:34` (conta e paciente), `resposta:…`. A unicidade
    por psicólogo é o que impede o mesmo lembrete de sair duas vezes, mesmo
    com dois disparos em paralelo.

    Não é `Auditado`: guarda números e o id da mensagem na Meta, nunca nome,
    telefone ou conteúdo. É registro de operação, não dado clínico.
    """

    assunto = models.CharField('assunto', max_length=80)
    simulado = models.BooleanField(
        'simulado', default=False,
        help_text='Registrado sem falar com a Meta (envio desligado).')
    # O id da mensagem na Meta. O clique do paciente em Sim/Não volta com este
    # id, e é por ele que o webhook reencontra a sessão. Vazio no simulado.
    wamid = models.CharField('id na Meta', max_length=128, blank=True)

    class Meta(ModeloDoPsicologo.Meta):
        db_table = 'lembrete_enviado'
        verbose_name = 'lembrete enviado'
        verbose_name_plural = 'lembretes enviados'
        ordering = ['-criado_em']
        constraints = [
            models.UniqueConstraint(
                fields=['psicologo', 'assunto'], name='um_lembrete_por_assunto'),
        ]
        indexes = [models.Index(fields=['psicologo', 'wamid'])]

    def __str__(self):
        return self.assunto
