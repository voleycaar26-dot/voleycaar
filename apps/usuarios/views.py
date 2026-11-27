from django.contrib import messages
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import reverse_lazy
from django.views.generic import CreateView, ListView, UpdateView

from .forms import AltaUsuarioForm
from .mixins import SoloSubcomisionMixin
from .models import Usuario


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


class UsuarioListView(SoloSubcomisionMixin, ListView):
    model = Usuario
    template_name = "usuarios/lista.html"
    context_object_name = "usuarios"
    ordering = ["first_name", "last_name"]

    def get_queryset(self):
        # Las cuentas del portal se ven en la ficha de cada jugador, no acá.
        return super().get_queryset().exclude(rol="jugador")


class UsuarioCreateView(SoloSubcomisionMixin, CreateView):
    model = Usuario
    form_class = AltaUsuarioForm
    template_name = "usuarios/form.html"
    success_url = reverse_lazy("usuarios:lista")

    def form_valid(self, form):
        usuario = form.save(commit=False)
        usuario.set_unusable_password()
        usuario.save()
        messages.success(
            self.request,
            f"{usuario} quedó habilitado. Ya puede entrar con Google usando "
            f"{usuario.email}. Si va a usar contraseña, asignásela desde el admin.",
        )
        return super().form_valid(form)


class UsuarioUpdateView(SoloSubcomisionMixin, UpdateView):
    model = Usuario
    form_class = AltaUsuarioForm
    template_name = "usuarios/form.html"
    success_url = reverse_lazy("usuarios:lista")

    def get_queryset(self):
        # Las cuentas del portal se manejan desde la ficha del jugador.
        return super().get_queryset().exclude(rol="jugador")
