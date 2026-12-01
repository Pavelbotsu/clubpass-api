from django.conf import settings
from django.db import models


class Club(models.Model):
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)

    def __str__(self) -> str:
        return self.name


class MembershipRole(models.TextChoices):
    OWNER = "owner", "Owner"
    ADMIN = "admin", "Admin"
    MEMBER = "member", "Member"


class ClubMembership(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="club_memberships"
    )
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(
        max_length=10, choices=MembershipRole.choices, default=MembershipRole.MEMBER
    )
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("user", "club"), name="clubs_membership_unique_user_club"
            ),
            # Partial unique index: among rows with role=owner, each club appears once.
            # Ownership transfer must demote the old owner before promoting the new one.
            models.UniqueConstraint(
                fields=("club",),
                condition=models.Q(role=MembershipRole.OWNER),
                name="clubs_membership_one_owner_per_club",
            ),
            # Django only enforces choices in forms; this enforces them in the database.
            models.CheckConstraint(
                condition=models.Q(role__in=MembershipRole.values),
                name="clubs_membership_role_valid",
            ),
        )

    def __str__(self) -> str:
        return f"{self.user} - {self.club} ({self.role})"
