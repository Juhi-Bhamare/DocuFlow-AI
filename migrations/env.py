# DOCUFLOW AI - ALEMBIC MIGRATION ENVIRONMENT

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from backend.app.db.base import DATABASE_SCHEMA
from backend.app.db.model_registry import target_metadata
from backend.app.services.database_config import (
    load_database_settings
)


# ==========================================
# 1. ALEMBIC CONFIGURATION
# ==========================================

config = context.config

if config.config_file_name is not None:
    fileConfig(
        config.config_file_name,
        disable_existing_loggers=False
    )


# ==========================================
# 2. DATABASE SCHEMA FILTERING
# ==========================================

def include_name(name, type_, parent_names):
    """Restrict automatic discovery to application tables."""

    if type_ == "schema":
        return name == DATABASE_SCHEMA

    if type_ == "table":
        return (
            parent_names["schema_qualified_table_name"]
            in target_metadata.tables
        )

    return True


# Common migration configuration.

MIGRATION_OPTIONS = {
    "target_metadata": target_metadata,
    "include_schemas": True,
    "include_name": include_name,
    "compare_type": True,
    "compare_server_default": True,
    "version_table": "alembic_version",
    "version_table_schema": DATABASE_SCHEMA,
    "transactional_ddl": True
}


# ==========================================
# 3. OFFLINE MIGRATIONS
# ==========================================

def run_migrations_offline():
    """
    Generate PostgreSQL migration SQL without
    connecting to the database.
    """

    context.configure(
        dialect_name="postgresql",
        literal_binds=True,
        **MIGRATION_OPTIONS
    )

    with context.begin_transaction():
        context.run_migrations()


# ==========================================
# 4. DATABASE SAFETY VERIFICATION
# ==========================================

def verify_database(connection):
    """Verify the migration target before making changes."""

    result = connection.execute(
        text("""
            SELECT
                current_database() AS database_name,
                current_user AS username,
                current_schema() AS default_schema,
                has_schema_privilege(
                    current_user,
                    :schema,
                    'USAGE'
                ) AS schema_usage,
                has_schema_privilege(
                    current_user,
                    :schema,
                    'CREATE'
                ) AS schema_create
        """),
        {"schema": DATABASE_SCHEMA}
    ).mappings().one()

    if result["database_name"] != "docuflow_ai":
        raise RuntimeError(
            "Migration stopped: unexpected database."
        )

    if result["username"] != "docuflow_app":
        raise RuntimeError(
            "Migration stopped: unexpected database user."
        )

    if result["default_schema"] != "public":
        raise RuntimeError(
            "Migration stopped: unexpected default schema."
        )

    if connection.dialect.default_schema_name != "public":
        raise RuntimeError(
            "Migration stopped: inconsistent schema reflection."
        )

    if not result["schema_usage"]:
        raise RuntimeError(
            "Migration stopped: schema usage permission missing."
        )

    if not result["schema_create"]:
        raise RuntimeError(
            "Migration stopped: schema creation permission missing."
        )

    # End the read-only verification transaction before
    # Alembic starts its own migration transaction.

    connection.commit()

    print("Migration Database: docuflow_ai")
    print("Migration User: docuflow_app")
    print("Target Schema:", DATABASE_SCHEMA)
    print("Registered Models:", len(target_metadata.tables))
    print("Migration Safety Checks: PASSED", flush=True)


# ==========================================
# 5. ONLINE MIGRATIONS
# ==========================================

def run_migrations_online():
    """
    Connect to PostgreSQL using private configuration
    and execute version-controlled migrations.
    """

    settings = load_database_settings()

    if settings.db_schema != DATABASE_SCHEMA:
        raise RuntimeError(
            "Configured schema does not match model metadata."
        )

    engine = create_engine(
        settings.build_database_url(),

        # Migration commands do not require a
        # persistent application connection pool.

        poolclass=NullPool,

        echo=False,
        hide_parameters=True,

        connect_args={
            "connect_timeout": settings.db_connect_timeout,
            "client_encoding": "UTF8",
            "application_name": "DocuFlow AI Migrations",

            # Keep the default reflection schema separate
            # from our explicitly qualified application schema.

            "options": "-c search_path=public"
        }
    )

    try:

        with engine.connect() as connection:

            verify_database(connection)

            context.configure(
                connection=connection,
                **MIGRATION_OPTIONS
            )

            with context.begin_transaction():
                context.run_migrations()

    finally:
        engine.dispose()


# ==========================================
# 6. MIGRATION EXECUTION MODE
# ==========================================

if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
