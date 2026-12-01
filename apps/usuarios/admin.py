from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.contrib.admin.widgets import FilteredSelectMultiple
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserChangeForm
from django.db.models import Count

from apps.activos.models import CoordinadorMaquina, Nivel, NodoActivo, OperadorMaquina

from .models import AceptacionTerminos, Rol, Usuario


def campo_maquinas():
    """Selector de dos listas (disponibles / elegidas) con buscador y "Elegir todas"."""
    return forms.ModelMultipleChoiceField(
        queryset=NodoActivo.objects.filter(nivel=Nivel.MAQUINA, is_active=True).order_by("nombre"),
        required=False, label="Máquinas",
        widget=FilteredSelectMultiple("máquinas", is_stacked=False),
        help_text="Solo para operadores y coordinadores. "
                  "Operador: al reportar entra directo a su máquina y en la bitácora ve solo estas máquinas. "
                  "Coordinador: ve en su bandeja y en la bitácora los reportes de estas máquinas, y recibe sus avisos; "
                  "una máquina puede tener varios coordinadores (por ejemplo, producción y mantenimiento). "
                  "Sin máquinas, el usuario ve toda la planta.",
    )


# Tabla donde se guardan las máquinas de cada rol: (modelo, campo del usuario).
TABLA_MAQUINAS = {Rol.COORDINADOR: (CoordinadorMaquina, "coordinador"), Rol.OPERADOR: (OperadorMaquina, "operador")}


class MaquinasMixin:
    def iniciar_maquinas(self):
        if self.instance.pk:
            modelo, campo = TABLA_MAQUINAS.get(self.instance.rol, (None, None))
            if modelo:
                self.fields["maquinas"].initial = list(
                    modelo.objects.filter(**{campo: self.instance}).values_list("maquina", flat=True))

    def clean(self):
        datos = super().clean()
        if datos.get("maquinas") and datos.get("rol") not in TABLA_MAQUINAS:
            self.add_error("maquinas", "Solo los operadores y coordinadores tienen máquinas. Quítelas o cambie el rol.")
        return datos


class CrearUsuarioForm(MaquinasMixin, forms.ModelForm):
    """Sin campos de contraseña: se asigna la contraseña inicial común."""

    maquinas = campo_maquinas()

    class Meta:
        model = Usuario
        fields = ["username", "nombre_visible", "first_name", "last_name", "rol"]


class EditarUsuarioForm(MaquinasMixin, UserChangeForm):
    maquinas = campo_maquinas()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.iniciar_maquinas()


def _poner_clave_inicial(usuario):
    usuario.set_password(settings.CLAVE_INICIAL)
    usuario.debe_cambiar_clave = True
    usuario.intentos_fallidos = 0
    usuario.bloqueado_hasta = None


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    add_form = CrearUsuarioForm
    form = EditarUsuarioForm
    list_display = ["username", "nombre_visible", "rol", "num_maquinas", "is_active", "debe_cambiar_clave",
                    "bloqueado_hasta", "last_login"]
    list_filter = ["rol", "is_active", "debe_cambiar_clave"]
    search_fields = ["username", "nombre_visible", "first_name", "last_name"]
    readonly_fields = ["intentos_fallidos", "last_login", "date_joined"]
    fieldsets = [
        (None, {"fields": ["username", "password"]}),
        ("Datos", {"fields": ["nombre_visible", "first_name", "last_name", "email"]}),
        ("Mantenimiento", {"fields": ["rol", "is_active", "debe_cambiar_clave", "intentos_fallidos", "bloqueado_hasta"]}),
        ("Máquinas (operadores y coordinadores)", {"fields": ["maquinas"]}),
        ("Fechas", {"fields": ["last_login", "date_joined"]}),
    ]
    add_fieldsets = [
        (None, {
            "fields": ["username", "nombre_visible", "first_name", "last_name", "rol"],
            "description": "La contraseña inicial se asigna sola. El usuario la cambia en su primer ingreso.",
        }),
        ("Máquinas (operadores y coordinadores)", {"fields": ["maquinas"]}),
    ]
    actions = ["restablecer_clave", "desbloquear"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            _num_coordinadas=Count("maquinas_coordinadas", distinct=True),
            _num_operadas=Count("maquinas_operadas", distinct=True))

    @admin.display(description="máquinas")
    def num_maquinas(self, obj):
        if obj.rol == Rol.COORDINADOR:
            return obj._num_coordinadas
        if obj.rol == Rol.OPERADOR:
            return obj._num_operadas or "toda la planta"
        return "—"

    def save_model(self, request, obj, form, change):
        if not change:
            _poner_clave_inicial(obj)
        # El rol administrador es quien entra al admin de Django.
        obj.is_staff = obj.is_superuser = obj.rol == Rol.ADMIN
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        # Deja en la tabla de su rol exactamente las máquinas elegidas, y vacía la del otro rol (si se cambió el rol).
        usuario = form.instance
        elegidas = {m.pk for m in form.cleaned_data.get("maquinas") or []}
        for rol, (modelo, campo) in TABLA_MAQUINAS.items():
            de_este_rol = elegidas if usuario.rol == rol else set()
            actuales = set(modelo.objects.filter(**{campo: usuario}).values_list("maquina", flat=True))
            modelo.objects.filter(**{campo: usuario, "maquina__in": actuales - de_este_rol}).delete()
            modelo.objects.bulk_create([modelo(**{campo: usuario, "maquina_id": pk}) for pk in de_este_rol - actuales])

    @admin.action(description="Restablecer contraseña inicial")
    def restablecer_clave(self, request, queryset):
        for usuario in queryset:
            _poner_clave_inicial(usuario)
            usuario.save()
        self.message_user(request, "Contraseña inicial restablecida. Deberán cambiarla al ingresar.", messages.SUCCESS)

    @admin.action(description="Desbloquear")
    def desbloquear(self, request, queryset):
        queryset.update(intentos_fallidos=0, bloqueado_hasta=None)
        self.message_user(request, "Usuarios desbloqueados.", messages.SUCCESS)


@admin.register(AceptacionTerminos)
class AceptacionTerminosAdmin(admin.ModelAdmin):
    list_display = ["usuario", "version", "fecha", "ip"]
    list_filter = ["version"]
    readonly_fields = ["usuario", "version", "fecha", "ip", "user_agent"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
