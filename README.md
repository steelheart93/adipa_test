# ADIPA - Coupon Management Microservice (Versión A - FastAPI)

Microservicio intermediario para la gestión avanzada de cupones de WooCommerce, diseñado para resolver limitaciones nativas (Categorías OR, validación de emails y concurrencia).

## Decisiones de Arquitectura 🏗️
1. **Base de Datos Local (SQLite):** Se utiliza SQLite con SQLAlchemy para mantener el tracking de usos (`usage_count`) y las restricciones de email de forma estrictamente local, cumpliendo con las reglas de negocio y evitando la dependencia del sistema de concurrencia de WooCommerce.
2. **Autenticación Interna (Docker Bypass):** Dado que el servidor web nativo de WordPress en Docker tiende a eliminar los headers de `Basic Auth` por políticas de seguridad de Apache, se implementó un *MU-Plugin* temporal (`force-admin.php`) durante el setup. Esto permite que el microservicio y WooCommerce confíen ciegamente en la red interna de Docker (`localhost:8080`), delegando toda la responsabilidad de seguridad externa al Header `X-API-Key` del microservicio.
3. **Pydantic + FastAPI:** Garantiza validación estricta de tipos de datos de entrada antes de siquiera intentar comunicarse con WooCommerce.

## Ejecución 🚀
El stack completo está dockerizado y se configura de forma desatendida.

```bash
# 1. Levantar la infraestructura (Base de datos, WordPress, y FastAPI)
docker compose up -d

# 2. ESPERAR 2-3 minutos a que el setup automático instale WooCommerce.
# Puedes ver el progreso con:
docker logs -f adipa_wp_setup

# 3. Aplicar el bypass de autenticación interna (requerido para WP en Docker)
docker compose run --rm --entrypoint bash wp-setup -c "mkdir -p /var/www/html/wp-content/mu-plugins && echo '<?php add_filter(\"determine_current_user\", function() { return 1; }, 999); add_action(\"rest_api_init\", function() { wp_set_current_user(1); }, 1);' > /var/www/html/wp-content/mu-plugins/force-admin.php"