from rest_framework import serializers

from apps.clubs.models import Club, ClubMembership, MembershipRole


class ClubSerializer(serializers.ModelSerializer[Club]):
    class Meta:
        model = Club
        fields = ("id", "name", "slug", "description", "created_at")
        read_only_fields = ("id", "created_at")


class ClubUpdateSerializer(serializers.ModelSerializer[Club]):
    # No slug here: it is the club's URL and stays fixed after creation.
    class Meta:
        model = Club
        fields = ("name", "description")


class ClubMemberSerializer(serializers.ModelSerializer[ClubMembership]):
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)

    class Meta:
        model = ClubMembership
        fields = ("id", "user_id", "email", "role", "joined_at")
        read_only_fields = fields


class MemberRoleSerializer(serializers.Serializer[ClubMembership]):
    role = serializers.ChoiceField(choices=(MembershipRole.ADMIN, MembershipRole.MEMBER))


class TransferOwnershipSerializer(serializers.Serializer[ClubMembership]):
    user_id = serializers.IntegerField(min_value=1)
