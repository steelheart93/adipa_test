#!/bin/bash
# Esperar a que WordPress esté respondiendo en el puerto 80
echo "Esperando a que WordPress inicie..."
while ! curl -s http://wordpress > /dev/null; do
    sleep 5
done

# Instalar WordPress
wp core install --url="http://localhost:8080" --title="ADIPA Test" --admin_user="admin" --admin_password="password" --admin_email="admin@adipa.cl" --path="/var/www/html" --allow-root

# Instalar y activar WooCommerce
wp plugin install woocommerce --activate --path="/var/www/html" --allow-root

# Forzar la creación de tablas de WooCommerce
wp wc update --path="/var/www/html" --allow-root

# Activar URLs amigables (Permalinks) para que la API REST funcione
wp rewrite structure '/%postname%/' --hard --path="/var/www/html" --allow-root

# Inyectar las API Keys fijas directamente en la base de datos (para que FastAPI las conozca)
wp db query "INSERT INTO wp_woocommerce_api_keys (user_id, description, permissions, consumer_key, consumer_secret, truncated_key) VALUES (1, 'FastAPI Key', 'read_write', 'ck_adipa_test_key', 'cs_adipa_test_secret', 'ck_adipa');" --path="/var/www/html" --allow-root

# Crear Categorías Seed
CAT_CURSOS=$(wp wc product_category create --name="Cursos" --user="admin" --porcelain --path="/var/www/html" --allow-root)
CAT_DIPLOMADOS=$(wp wc product_category create --name="Diplomados" --user="admin" --porcelain --path="/var/www/html" --allow-root)

# Crear Productos Seed
wp wc product create --name="Curso Psicología Clínica" --type="simple" --regular_price="50000" --categories="[{\"id\":$CAT_CURSOS}]" --user="admin" --path="/var/www/html" --allow-root
wp wc product create --name="Curso Terapia Breve" --type="simple" --regular_price="45000" --categories="[{\"id\":$CAT_CURSOS}]" --user="admin" --path="/var/www/html" --allow-root
wp wc product create --name="Diplomado Salud Mental" --type="simple" --regular_price="150000" --categories="[{\"id\":$CAT_DIPLOMADOS}]" --user="admin" --path="/var/www/html" --allow-root
wp wc product create --name="Diplomado Psiquiatría" --type="simple" --regular_price="200000" --categories="[{\"id\":$CAT_DIPLOMADOS}]" --user="admin" --path="/var/www/html" --allow-root

echo "¡Setup de WooCommerce completado con éxito!"