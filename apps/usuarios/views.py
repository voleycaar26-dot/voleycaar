from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.views import LoginView, LogoutView
from django.db.models import Q
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.views.generic import CreateView, ListView, UpdateView

from .forms import AltaUsuarioForm
from .models import Usuario
from .permisos import SECCIONES, plantilla


class EntrarView(LoginView):
    template_name = "registration/entrar.html"
    redirect_authenticated_user = True

    def form_valid(self, form):
        usuario = form.get_user()
        if not usuario.habilitado:
            messages.error(self.request, "Tu usuario está deshabilitado.")
            return self.form_invalid(form)
        # Sin "Recordarme" la sesión muere al cerrar el navegador. Importa en los
        # celulares y computadoras que se comparten en el club.
        if not self.request.POST.get("recordarme"):
            self.request.session.set_expiry(0)
        return super().form_valid(form)

    def get_default_redirect_url(self):
        if getattr(self.request.user, "es_jugador", False):
            return reverse_lazy("portal:inicio")
        return super().get_default_redirect_url()


class SalirView(LogoutView):
    next_page = reverse_lazy("usuarios:entrar")


class SoloDueniaMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Usuarios, permisos y actividad: solo la dueña del sistema."""

    def test_func(self):
        return self.request.user.es_duenia

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            messages.error(self.request, "Esa sección la maneja solo la administradora del sistema.")
            return redirect("core:tablero")
        return super().handle_no_permission()


class UsuarioListView(SoloDueniaMixin, ListView):
    model = Usuario
    template_name = "usuarios/lista.html"
    context_object_name = "usuarios"
    ordering = ["first_name", "last_name"]

    def get_queryset(self):
        # Las cuentas del portal se ven en la ficha de cada jugador, no acá.
        return super().get_queryset().exclude(rol="jugador")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["secciones"] = SECCIONES
        return ctx


class _FormUsuario(SoloDueniaMixin):
    model = Usuario
    form_class = AltaUsuarioForm
    template_name = "usuarios/form.html"
    success_url = reverse_lazy("usuarios:lista")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["plantillas"] = {rol: plantilla(rol) for rol in ("subcomision", "tesoreria", "profesor")}
        return ctx


class UsuarioCreateView(_FormUsuario, CreateView):
    extra_context = {"titulo": "Nuevo usuario de la comisión"}

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        messages.success(
            self.request,
            f"{self.object} ya puede entrar con el usuario «{self.object.username}» y la contraseña "
            "provisoria que le pusiste. La primera vez la app le va a pedir cambiarla.",
        )
        return respuesta


class UsuarioUpdateView(_FormUsuario, UpdateView):
    extra_context = {"titulo": "Editar usuario"}

    def get_queryset(self):
        # Las cuentas del portal se manejan desde la ficha del jugador.
        return super().get_queryset().exclude(rol="jugador")

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        if form.cleaned_data.get("clave_provisoria"):
            messages.success(self.request, f"Le pusiste una contraseña provisoria a {self.object}. Pasásela.")
        else:
            messages.success(self.request, f"Guardado. Los permisos de {self.object} ya rigen.")
        return respuesta


class CambiarClaveView(LoginRequiredMixin, auth_views.PasswordChangeView):
    """La primera vez (o después de una contraseña provisoria): elegir una propia."""

    template_name = "usuarios/cambiar_clave.html"
    success_url = reverse_lazy("core:tablero")

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        self.request.user.debe_cambiar_clave = False
        self.request.user.save(update_fields=["debe_cambiar_clave"])
        messages.success(self.request, "Listo, ya tenés tu contraseña.")
        return respuesta


class ActividadView(SoloDueniaMixin, ListView):
    """Qué hizo cada usuario. Solo la dueña del sistema."""

    template_name = "usuarios/actividad.html"
    context_object_name = "registros"
    paginate_by = 100

    def get_queryset(self):
        from .models import Actividad

        qs = Actividad.objects.select_related("usuario")
        g = self.request.GET
        if g.get("usuario"):
            qs = qs.filter(usuario_id=g["usuario"])
        if g.get("tipo"):
            qs = qs.filter(tipo=g["tipo"])
        if g.get("desde"):
            qs = qs.filter(cuando__date__gte=g["desde"])
        if g.get("hasta"):
            qs = qs.filter(cuando__date__lte=g["hasta"])
        if g.get("q"):
            qs = qs.filter(Q(accion__icontains=g["q"]) | Q(detalle__icontains=g["q"]) | Q(quien__icontains=g["q"]))
        return qs

    def get_context_data(self, **kwargs):
        from .models import Actividad

        ctx = super().get_context_data(**kwargs)
        ctx["usuarios"] = Usuario.objects.order_by("rol", "first_name", "username")
        ctx["tipos"] = Actividad.Tipo.choices
        ctx["filtros"] = self.request.GET
        sin_pagina = self.request.GET.copy()
        sin_pagina.pop("page", None)
        ctx["filtros_url"] = sin_pagina.urlencode()
        return ctx
