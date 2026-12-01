"""Base de admin que respeita o isolamento entre psicólogos (FUND-07).

O admin usa o manager sem escopo por construção — é ele que enxerga tudo. Para
um usuário que não é superusuário, isso vazaria dado de outro consultório, então
o filtro é aplicado aqui.
"""

from django.contrib import admin


class AdminDoPsicologo(admin.ModelAdmin):
    """Registra models de tenant sem abrir o dado de todo mundo."""

    def get_queryset(self, request):
        consulta = super().get_queryset(request)
        if request.user.is_superuser:
            return consulta
        return consulta.filter(psicologo=request.user)

    def save_model(self, request, obj, form, change):
        if not change and not getattr(obj, 'psicologo_id', None):
            obj.psicologo = request.user
        super().save_model(request, obj, form, change)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        """Não oferecer, num select, o paciente de outro psicólogo."""
        if not request.user.is_superuser and db_field.name != 'psicologo':
            modelo = db_field.remote_field.model
            if hasattr(modelo, 'objetos') and hasattr(modelo.objetos, 'do'):
                kwargs['queryset'] = modelo.objetos.do(request.user)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)
