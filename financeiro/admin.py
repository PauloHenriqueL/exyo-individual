from django.contrib import admin

from core.admin import AdminDoPsicologo

from .models import (
    AplicacaoDeRecebimento, BaixaDeDespesa, CategoriaDespesa, ContaAReceber,
    Despesa, DocumentoFiscal, FaixaIRPF, Recebimento, RecebimentoExterno,
    ReceitaExterna, TabelaIRPF,
)


class AplicacaoInline(admin.TabularInline):
    model = AplicacaoDeRecebimento
    extra = 0
    fields = ['conta', 'valor_aplicado']
    readonly_fields = ['conta', 'valor_aplicado']


@admin.register(ContaAReceber)
class ContaAdmin(AdminDoPsicologo):
    list_display = ['caso', 'descricao', 'vencimento', 'valor', 'valor_pago',
                    'situacao', 'psicologo']
    list_filter = ['situacao', 'origem']
    search_fields = ['caso__participacoes__paciente__nome_completo', 'descricao']
    date_hierarchy = 'vencimento'
    readonly_fields = ['valor_pago']  # escrito só por financeiro.servicos


@admin.register(Recebimento)
class RecebimentoAdmin(AdminDoPsicologo):
    list_display = ['caso', 'data', 'valor', 'forma', 'estornado_em', 'psicologo']
    list_filter = ['forma']
    search_fields = ['caso__participacoes__paciente__nome_completo']
    date_hierarchy = 'data'
    inlines = [AplicacaoInline]


@admin.register(CategoriaDespesa)
class CategoriaAdmin(AdminDoPsicologo):
    list_display = ['nome', 'dedutivel', 'psicologo']
    list_filter = ['dedutivel']
    search_fields = ['nome']


@admin.register(Despesa)
class DespesaAdmin(AdminDoPsicologo):
    list_display = ['descricao', 'categoria', 'vencimento', 'valor', 'mensal', 'fim',
                    'psicologo']
    list_filter = ['mensal', 'categoria']
    search_fields = ['descricao']
    date_hierarchy = 'vencimento'


@admin.register(BaixaDeDespesa)
class BaixaDeDespesaAdmin(AdminDoPsicologo):
    list_display = ['despesa', 'mes', 'pago_em', 'valor', 'psicologo']
    date_hierarchy = 'pago_em'


@admin.register(ReceitaExterna)
class ReceitaExternaAdmin(AdminDoPsicologo):
    list_display = ['descricao', 'vencimento', 'valor', 'forma', 'mensal', 'fim',
                    'entra_no_carne_leao', 'psicologo']
    list_filter = ['mensal', 'entra_no_carne_leao']
    search_fields = ['descricao']
    date_hierarchy = 'vencimento'


@admin.register(RecebimentoExterno)
class RecebimentoExternoAdmin(AdminDoPsicologo):
    list_display = ['receita', 'mes', 'recebido_em', 'valor', 'psicologo']
    date_hierarchy = 'recebido_em'


@admin.register(DocumentoFiscal)
class DocumentoFiscalAdmin(AdminDoPsicologo):
    list_display = [
        'referencia', 'caso', 'competencia', 'valor', 'situacao', 'numero',
    ]
    list_filter = ['situacao', 'competencia']
    search_fields = ['referencia', 'numero', 'caso__participacoes__paciente__nome_completo']
    date_hierarchy = 'competencia'

    # Nada de editar nota à mão. O documento é reflexo do que foi mandado ao
    # fornecedor; mexer aqui faria o nosso registro divergir do dele em
    # silêncio, que é a pior forma de errar em coisa fiscal. O admin serve para
    # **ver** — inclusive o payload enviado, quando o suporte precisar saber o
    # que exatamente saiu daqui.
    readonly_fields = [
        'referencia', 'id_externo', 'numero', 'situacao', 'tentativas',
        'ultimo_erro', 'payload_enviado', 'xml', 'pdf', 'perfil_fiscal',
        'caso', 'competencia', 'valor', 'discriminacao',
    ]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class FaixaInline(admin.TabularInline):
    model = FaixaIRPF
    extra = 0
    fields = ['limite', 'aliquota', 'parcela_deduzir']


@admin.register(TabelaIRPF)
class TabelaIRPFAdmin(admin.ModelAdmin):
    """A tabela é nacional, então não herda de `AdminDoPsicologo`.

    É aqui que se cadastra a tabela do ano novo e se liga o redutor quando o
    contador confirmar que ele vale para o carnê-leão — sem tocar em código,
    que é a razão de ela ser dado (C5).
    """

    list_display = ['ano', 'deducao_por_dependente', 'redutor_ativo']
    inlines = [FaixaInline]
    fieldsets = [
        (None, {'fields': ['ano', 'deducao_por_dependente', 'fonte']}),
        ('Redutor da Lei 15.270/2025', {
            'description': (
                'Desligado por padrão: há divergência sobre o redutor valer '
                'para o carnê-leão do autônomo. Ligar sem confirmação faz o '
                'cliente recolher a menos e pagar multa.'
            ),
            'fields': ['redutor_ativo', 'redutor_isencao_ate', 'redutor_teto',
                       'redutor_constante', 'redutor_coeficiente'],
        }),
    ]
