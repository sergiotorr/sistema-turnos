
from django.db import migrations


def inicializar_datos(apps, schema_editor):
    Zona = apps.get_model("turnos", "Zona")
    Tramite = apps.get_model("turnos", "Tramite")
    Group = apps.get_model("auth", "Group")

    # Crear grupo Jefes
    Group.objects.get_or_create(name="Jefes")

    # Crear o asociar el trámite Otro a todas las zonas
    for zona in Zona.objects.all():

        tramite_otro = (
            Tramite.objects
            .filter(zonas=zona, nombre="Otro")
            .first()
        )

        if tramite_otro is None:
            tramite_otro, _ = Tramite.objects.get_or_create(
                nombre="Otro",
                es_otro=True,
                defaults={
                    "estado_disponibilidad": True,
                },
            )

            tramite_otro.zonas.add(zona)

        else:
            tramite_otro.es_otro = True
            tramite_otro.estado_disponibilidad = True
            tramite_otro.save(
                update_fields=[
                    "es_otro",
                    "estado_disponibilidad",
                ]
            )


class Migration(migrations.Migration):

    dependencies = [
        ('turnos', '0012_tramite_es_otro_turno_correo_ciudadano_and_more'),
        ('auth', '0012_alter_user_first_name_max_length'),
    ]

    operations = [
        migrations.RunPython(
            inicializar_datos,
            migrations.RunPython.noop,
        ),
    ]
