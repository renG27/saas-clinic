# ============================================================
# CLINIC SAAS — Makefile
# ============================================================

.PHONY: help dev prod up down restart logs shell \
        wa-up wa-down wa-logs wa-shell wa-sessions \
        install-module update-module install-all update-all \
        backup restore ssl-wildcard status list-clinics add-clinic

ODOO_CONTAINER  = clinic_odoo
DB_CONTAINER    = clinic_db
REDIS_CONTAINER = clinic_redis
WA_CONTAINER    = clinic_wa_gateway
COMPOSE         = docker compose -f docker-compose.yml
COMPOSE_WA      = docker compose -f docker-compose.wa.yml
DB_NAME        ?= clinic_dev

help: ## Tampilkan semua perintah
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-22s\033[0m %s\n", $$1, $$2}'

# ── Environment Switch ────────────────────────────────────────
dev: ## Switch ke mode DEV (localhost:8080, no SSL, company_id param)
	@echo "Switching to DEV mode..."
	@cp .env.dev .env 2>/dev/null || true
	@grep -q "^APP_ENV=" .env && sed -i 's/^APP_ENV=.*/APP_ENV=dev/' .env || echo "APP_ENV=dev" >> .env
	@grep -q "^BASE_DOMAIN=" .env && sed -i 's/^BASE_DOMAIN=.*/BASE_DOMAIN=/' .env || echo "BASE_DOMAIN=" >> .env
	@grep -q "^DB_NAME=" .env && sed -i 's/^DB_NAME=.*/DB_NAME=clinic_dev/' .env || echo "DB_NAME=clinic_dev" >> .env
	@grep -q "^NGINX_HTTP_PORT=" .env && sed -i 's/^NGINX_HTTP_PORT=.*/NGINX_HTTP_PORT=8080/' .env || echo "NGINX_HTTP_PORT=8080" >> .env
	@echo "✓ DEV mode aktif"
	@echo "  Akses: http://localhost:8080"
	@echo "  Switch klinik: http://localhost:8080/patient/dashboard?company_id=2"

prod: ## Switch ke mode PROD (domain + SSL + subdomain)
	@if [ ! -f .env.prod ]; then \
		echo "ERROR: .env.prod belum ada. Buat dulu:"; \
		echo "  cp .env.example .env.prod && nano .env.prod"; \
		exit 1; \
	fi
	@echo "Switching to PROD mode..."
	@cp .env.prod .env
	@echo "✓ PROD mode aktif"
	@echo "  Pastikan SSL cert sudah ada di ./ssl/"
	@echo "  Pastikan DNS wildcard sudah pointing ke server ini"

# ── Odoo Stack ───────────────────────────────────────────────
up: ## Start semua service
	$(COMPOSE) --env-file .env up -d
	@echo "✓ Stack running — $(shell grep APP_ENV .env 2>/dev/null | cut -d= -f2) mode"
	@echo "  Dev:  http://localhost:8080"
	@echo "  Prod: https://$(shell grep BASE_DOMAIN .env 2>/dev/null | cut -d= -f2)"

down: ## Stop semua service
	$(COMPOSE) down

restart: ## Restart Odoo container saja
	$(COMPOSE) restart odoo

logs: ## Log semua service
	$(COMPOSE) logs -f --tail=100

logs-odoo: ## Log Odoo
	$(COMPOSE) logs -f --tail=200 odoo

logs-nginx: ## Log Nginx
	$(COMPOSE) logs -f --tail=100 nginx

shell: ## Shell ke Odoo container
	docker exec -it $(ODOO_CONTAINER) bash

db-shell: ## psql shell
	docker exec -it $(DB_CONTAINER) psql -U odoo -d $(DB_NAME)

redis-shell: ## Redis CLI
	@PASS=$$(grep REDIS_PASSWORD .env | cut -d= -f2); \
	docker exec -it $(REDIS_CONTAINER) redis-cli -a $$PASS

# ── WA Gateway ───────────────────────────────────────────────
wa-up: ## Start WA Gateway
	$(COMPOSE_WA) --env-file .env up -d

wa-down: ## Stop WA Gateway
	$(COMPOSE_WA) down

wa-restart: ## Restart WA Gateway
	$(COMPOSE_WA) restart wa-gateway

wa-logs: ## Log WA Gateway
	$(COMPOSE_WA) logs -f --tail=200 wa-gateway

wa-shell: ## Shell ke WA Gateway
	docker exec -it $(WA_CONTAINER) sh

wa-sessions: ## Lihat semua WA session aktif
	docker exec -it $(WA_CONTAINER) ls -la /app/sessions/

wa-queue-status: ## Status WA queue di Redis
	@PASS=$$(grep REDIS_PASSWORD .env | cut -d= -f2); \
	echo "Queue pending:"; \
	docker exec $(REDIS_CONTAINER) redis-cli -a $$PASS LLEN wa:outbound

# ── Module Management ────────────────────────────────────────
install-module: ## Install modul. Usage: make install-module MODULE=clinic_core_saas
	@if [ -z "$(MODULE)" ]; then echo "Usage: make install-module MODULE=nama_modul"; exit 1; fi
	$(COMPOSE) run --rm odoo odoo \
		-c /etc/odoo/odoo.conf \
		-d $(DB_NAME) \
		--stop-after-init \
		-i $(MODULE)

update-module: ## Update modul. Usage: make update-module MODULE=clinic_core_saas
	@if [ -z "$(MODULE)" ]; then echo "Usage: make update-module MODULE=nama_modul"; exit 1; fi
	$(COMPOSE) run --rm odoo odoo \
		-c /etc/odoo/odoo.conf \
		-d $(DB_NAME) \
		--stop-after-init \
		-u $(MODULE)

install-all: ## Install semua modul klinik
	@for mod in clinic_core_saas clinic_emr_saas clinic_pharmacy_saas clinic_billing_saas; do \
		echo "Installing $$mod..."; \
		$(MAKE) install-module MODULE=$$mod DB_NAME=$(DB_NAME); \
	done

update-all: ## Update semua modul klinik
	@for mod in clinic_core_saas clinic_emr_saas clinic_pharmacy_saas clinic_billing_saas; do \
		echo "Updating $$mod..."; \
		$(MAKE) update-module MODULE=$$mod DB_NAME=$(DB_NAME); \
	done

# ── Clinic / Subdomain Management ────────────────────────────
list-clinics: ## List semua klinik dan subdomain
	@docker exec $(DB_CONTAINER) psql -U odoo -d $(DB_NAME) -c \
		"SELECT id, name, clinic_subdomain, wa_session_status FROM res_company WHERE clinic_subdomain IS NOT NULL ORDER BY id;" \
		2>/dev/null || echo "Database belum ada atau modul belum diinstall"

add-clinic: ## Tambah klinik baru (edit scripts/add_clinic.py dulu)
	docker exec -it $(ODOO_CONTAINER) python3 /mnt/extra-addons/scripts/add_clinic.py

set-env-config: ## Sync APP_ENV dari .env ke Odoo ir.config_parameter
	@APP_ENV=$$(grep ^APP_ENV .env | cut -d= -f2); \
	BASE_DOMAIN=$$(grep ^BASE_DOMAIN .env | cut -d= -f2); \
	echo "Setting: APP_ENV=$$APP_ENV, BASE_DOMAIN=$$BASE_DOMAIN"; \
	docker exec $(ODOO_CONTAINER) python3 -c "\
import odoo; from odoo.tools import config; config.parse_config(['-c','/etc/odoo/odoo.conf']); \
from odoo import registry, api, SUPERUSER_ID; \
reg = registry('$(DB_NAME)'); cr = reg.cursor(); \
env = api.Environment(cr, SUPERUSER_ID, {}); \
p = env['ir.config_parameter']; \
p.set_param('clinic.app_env','$$APP_ENV'); \
p.set_param('clinic.base_domain','$$BASE_DOMAIN'); \
cr.commit(); print('Config updated: app_env=$$APP_ENV, base_domain=$$BASE_DOMAIN')"

clinic-url: ## Generate URL untuk semua klinik (tergantung APP_ENV)
	@APP_ENV=$$(grep ^APP_ENV .env | cut -d= -f2); \
	BASE_DOMAIN=$$(grep ^BASE_DOMAIN .env | cut -d= -f2); \
	echo "=== URL Klinik (mode: $$APP_ENV) ==="; \
	if [ "$$APP_ENV" = "prod" ]; then \
		docker exec $(DB_CONTAINER) psql -U odoo -d $(DB_NAME) -t -c \
		"SELECT '  ' || name || ': https://' || clinic_subdomain || '.$$BASE_DOMAIN' FROM res_company WHERE clinic_subdomain IS NOT NULL;" 2>/dev/null; \
	else \
		docker exec $(DB_CONTAINER) psql -U odoo -d $(DB_NAME) -t -c \
		"SELECT '  ' || name || ': http://localhost:8080/patient/dashboard?company_id=' || id FROM res_company WHERE clinic_subdomain IS NOT NULL;" 2>/dev/null; \
	fi

# ── Backup & Restore ─────────────────────────────────────────
backup: ## Backup database
	@mkdir -p backups
	@TIMESTAMP=$$(date +%Y%m%d_%H%M%S); \
	docker exec $(DB_CONTAINER) pg_dump -U odoo -d $(DB_NAME) \
		| gzip > backups/$(DB_NAME)_$$TIMESTAMP.sql.gz; \
	echo "✓ Backup: backups/$(DB_NAME)_$$TIMESTAMP.sql.gz"

restore: ## Restore database. Usage: make restore FILE=backups/xxx.sql.gz
	@if [ -z "$(FILE)" ]; then echo "Usage: make restore FILE=path/to/backup.sql.gz"; exit 1; fi
	@read -p "WARNING: Database $(DB_NAME) akan di-reset. Ketik 'yes': " c; [ "$$c" = "yes" ] || exit 1
	docker exec $(DB_CONTAINER) dropdb -U odoo --if-exists $(DB_NAME)
	docker exec $(DB_CONTAINER) createdb -U odoo $(DB_NAME)
	gunzip -c $(FILE) | docker exec -i $(DB_CONTAINER) psql -U odoo -d $(DB_NAME)
	@echo "✓ Restored dari $(FILE)"

# ── SSL (prod only) ──────────────────────────────────────────
ssl-wildcard: ## Generate wildcard SSL cert via DNS challenge (prod)
	@DOMAIN=$$(grep ^BASE_DOMAIN .env | cut -d= -f2); \
	EMAIL=$$(grep ^LETSENCRYPT_EMAIL .env | cut -d= -f2); \
	echo "Generating wildcard cert untuk *.$$DOMAIN dan $$DOMAIN"; \
	echo "PERLU: certbot dengan DNS plugin (cloudflare/route53/dll)"; \
	certbot certonly \
		--manual \
		--preferred-challenges dns \
		--email $$EMAIL \
		--agree-tos \
		-d $$DOMAIN \
		-d "*.$$DOMAIN"; \
	mkdir -p ssl; \
	cp /etc/letsencrypt/live/$$DOMAIN/fullchain.pem ssl/; \
	cp /etc/letsencrypt/live/$$DOMAIN/privkey.pem ssl/; \
	echo "✓ SSL cert disalin ke ./ssl/"

# ── Status ───────────────────────────────────────────────────
status: ## Status semua container
	@echo "=== APP_ENV: $$(grep ^APP_ENV .env 2>/dev/null | cut -d= -f2) ==="
	@echo ""
	@echo "--- ODOO STACK ---"
	$(COMPOSE) ps
	@echo ""
	@echo "--- WA GATEWAY ---"
	$(COMPOSE_WA) ps 2>/dev/null || echo "(tidak jalan)"
