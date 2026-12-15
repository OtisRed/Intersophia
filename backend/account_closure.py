"""Operator workflow for verified account closure requests."""
import json
import time
from urllib.parse import parse_qs, urlsplit

import click
from flask import current_app
from flask.cli import with_appcontext

from database import account_closure as repository
from database.accounts import find_account
from database.database import get_db, transaction


def _id(value):
    if isinstance(value, bool):
        raise ValueError
    parsed = int(value)
    if not isinstance(value, (str, int)) or not 0 < parsed < 2**63:
        raise ValueError
    if isinstance(value, str) and str(parsed) != value:
        raise ValueError
    return parsed


def _items(data):
    return {_id(key): value for key, value in data.items()}


def _parse(file):
    try:
        review = json.load(file)
        if set(review) != {"topics", "annotations", "reviewed_public_issues"}:
            raise ValueError
        topics = _items(review["topics"])
        annotations = _items(review["annotations"])
        for value in topics.values():
            if value is not None and (not isinstance(value, dict) or set(value) != {"title", "description"}):
                raise ValueError
        for value in annotations.values():
            if value is None:
                continue
            if not isinstance(value, dict) or set(value) != {"comment", "replies"}:
                raise ValueError
            value["replies"] = _items(value["replies"])
        if not isinstance(review["reviewed_public_issues"], list):
            raise ValueError
        return {"topics": topics, "annotations": annotations,
                "reviewed_public_issues": {_id(value) for value in review["reviewed_public_issues"]}}
    except (AttributeError, TypeError, ValueError):
        raise click.ClickException("Invalid reviewed-materials JSON.") from None


@click.command("close-account")
@click.argument("user_id", type=click.IntRange(1, 2**63 - 1))
@click.option("--reviewed-materials", type=click.File("r", encoding="utf-8"), required=True)
@click.option("--confirmed", is_flag=True, help="Confirm the verified request and completed review.")
@with_appcontext
def close_account(user_id, reviewed_materials, confirmed):
    """Close the account after verifying the request and reviewing affected content."""
    if not confirmed:
        raise click.ClickException("Confirm the verified account closure and material review.")
    if current_app.config["PUBLIC_ORIGIN"] != "https://dev.intersophia.pl":
        raise click.ClickException("Account closure is enabled on staging only.")
    if not current_app.testing:
        dsn = urlsplit(current_app.config.get("POSTGRES_DSN") or "")
        if dsn.path != "/intersophia_dev" or parse_qs(dsn.query).get("sslmode") != ["verify-full"]:
            raise click.ClickException("Expected the staging PostgreSQL database with verified TLS.")
    review = _parse(reviewed_materials)
    connection = get_db()
    try:
        with transaction(connection, write=True):
            account = find_account(connection, "id", user_id)
            if account is None or account["google_sub"] == repository.ANONYMOUS_SUBJECT:
                raise repository.ClosureError("Account not found.")
            result = repository.close(connection, account, review, int(time.time()))
    except repository.ClosureError as error:
        raise click.ClickException(str(error)) from None
    click.echo(json.dumps(result, sort_keys=True))
