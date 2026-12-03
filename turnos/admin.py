
from django.contrib import admin
from .models import (
    Zona,
    Tramite,
    Requisito,
    Ventanilla,
    Turno,
    Encuesta,
    ContadorTurno,
    PerfilFuncionario,
)


@admin.register(PerfilFuncionario)
class PerfilFuncionarioAdmin(admin.ModelAdmin):
    list_display = ('usuario', 'estado_operativo', 'activo')
    list_filter = ('estado_operativo', 'activo', 'zonas')
    search_fields = (
        'usuario__username',
        'usuario__first_name',
        'usuario__last_name'
    )
    filter_horizontal = ('zonas',)


@admin.register(Ventanilla)
class VentanillaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'zona', 'activa', 'funcionario_actual')
    list_filter = ('activa', 'zona')
    search_fields = (
        'nombre',
        'zona__nombre',
        'funcionario_actual__username'
    )


admin.site.register(Zona)
admin.site.register(Tramite)
admin.site.register(Requisito)
admin.site.register(Turno)
admin.site.register(Encuesta)
admin.site.register(ContadorTurno)
