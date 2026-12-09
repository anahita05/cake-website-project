from django.contrib.auth.models import UserManager as DjangoUserManager


class UserManager(DjangoUserManager):
    """Store emails lowercased and resolve them case-insensitively."""

    @classmethod
    def normalize_email(cls, email):
        # super() lowercases only the domain; we want the whole address.
        return (email or "").strip().lower()

    def get_by_natural_key(self, username):
        # ModelBackend.authenticate() uses this for USERNAME_FIELD lookups.
        field = self.model.USERNAME_FIELD
        return self.get(**{f"{field}__iexact": username})

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        # The person running manage.py owns the deployment; don't make them
        # click a verification link before they can use the API.
        extra_fields.setdefault("email_verified", True)
        return super().create_superuser(username, email, password, **extra_fields)
