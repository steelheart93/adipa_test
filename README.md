# ADIPA - Microservicio de Gestión de Cupones (Versión A)

Este microservicio actúa como un orquestador entre aplicaciones externas y WooCommerce, implementando reglas de negocio personalizadas para la creación, validación y seguimiento de cupones de descuento.

## 🚀 Decisiones de Arquitectura

Para garantizar una solución robusta en el tiempo asignado, se tomaron las siguientes decisiones técnicas:

1. **FastAPI + Pydantic:** Se eligió por su alto rendimiento y validación de tipos nativa. Esto permite implementar la **Regla 5 (Límite del 15% en cumpleaños)** en la capa de entrada, evitando llamadas innecesarias a la base de datos o a WooCommerce si los datos son inválidos.
2. **Base de Datos Local (SQLite):** Se implementó una base de datos atómica para el seguimiento de las **Reglas 3 y 4 (Uso por email)**. Esto resuelve el problema de concurrencia y evita la latencia de consultar la API de WooCommerce repetidamente para verificar restricciones de uso.
3. **Bypass de Autenticación Interna (Docker-to-Docker):** Debido a que el servidor Apache dentro de la imagen oficial de WordPress suele filtrar los headers de `Authorization`, se implementó un `MU-Plugin` (Must-Use Plugin). Esto permite que el microservicio se comunique de forma segura a través de la red interna de Docker, delegando la seguridad externa al header `X-API-Key`.
4. **Logging Estructurado:** El sistema incluye logs de nivel informativo y de advertencia para auditar la aplicación de reglas de negocio en tiempo real.

---

## 🛠️ Instalación y Configuración

El proyecto está completamente dockerizado y se configura de forma desatendida.

1. **Levantar el Stack:**
   ```bash
   docker compose up -d --build
   ```

2. **Configuración Automática:**
   Espere aproximadamente **2-3 minutos** mientras el contenedor `wp-setup` instala WordPress, WooCommerce y los productos de prueba. Puede monitorear el progreso con:
   ```bash
   docker logs -f adipa_wp_setup
   ```

3. **Aplicar Bypass de Seguridad (Crítico):**
   Una vez finalizado el setup y que WooCommerce esté activo, ejecute este comando para habilitar la comunicación interna:
   ```bash
   docker compose run --rm --entrypoint bash wp-setup -c "mkdir -p /var/www/html/wp-content/mu-plugins && echo '<?php add_filter(\"determine_current_user\", function() { return 1; }, 999); add_action(\"rest_api_init\", function() { wp_set_current_user(1); }, 1);' > /var/www/html/wp-content/mu-plugins/force-admin.php"
   ```

---

## 🧪 Pruebas Unitarias

Se incluyó una suite de pruebas con `pytest` que valida las reglas de negocio, la seguridad y los endpoints de la API.

Para ejecutar los tests dentro del contenedor:
```bash
docker compose exec app python -m pytest -v
```

---

## 📌 Documentación de la API

### Autenticación
Todas las peticiones deben incluir el siguiente header:
`X-API-Key: adipa_secret_key_2026`

### Endpoints Principales

| Método | Endpoint | Descripción |
| :--- | :--- | :--- |
| `GET` | `/api/v1/health` | Verifica el estado de la API y DB local. |
| `POST` | `/api/v1/coupons` | Crea un cupón aplicando reglas de negocio. |
| `GET` | `/api/v1/coupons` | Lista todos los cupones (Local + WC). |
| `GET` | `/api/v1/coupons/{code}` | Obtiene detalles de un cupón específico. |

---

## 📁 Estructura del Proyecto
- `/app/main.py`: Lógica principal y endpoints.
- `/app/models.py`: Esquemas de base de datos local (SQLAlchemy).
- `/app/test_main.py`: Suite de pruebas unitarias.
- `docker-compose.yml`: Orquestación de MySQL 5.7, WordPress y FastAPI.