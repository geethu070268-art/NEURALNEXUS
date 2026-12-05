"""Local staff account setup for the canteen demo."""
import click

from ...services.canteen_service import create_staff


def register_cli_commands(app):
    @app.cli.command("create-staff")
    @click.argument("username")
    @click.option("--name", "full_name", help="Name shown in the canteen portal.")
    @click.option(
        "--role",
        type=click.Choice(["staff", "manager"], case_sensitive=False),
        default="staff",
        show_default=True,
    )
    def create_staff_command(username, full_name, role):
        """Create a canteen login account; the password is entered privately."""
        name = full_name or click.prompt("Staff full name")
        password = click.prompt("Password", hide_input=True, confirmation_prompt=True)
        try:
            staff_id = create_staff(
                username=username.strip(),
                full_name=name.strip(),
                password=password,
                role=role.lower(),
            )
        except ValueError as exc:
            raise click.ClickException(str(exc)) from exc
        click.echo(f"Created {role.lower()} account '{username}' (id {staff_id}).")
