"""
Deterministic fake-value generator with caching.

Wraps Faker so the same original PII always maps to the same fake value
everywhere in the document. E.g., "Rashi Patil" → same fake name on
every occurrence; a matching fake email is derived from the fake name.

Phone number typo assumption: The assignment's example table shows
+91 9876543210 → +91 9876543210 (same value). We treat this as a likely
typo and generate a *different* fake phone number for consistency.
This is documented in the README.
"""

import hashlib
from typing import Dict, Tuple

from faker import Faker


class FakerCache:
    """
    Deterministic PII faker with a (entity_type, original_text) → fake_value cache.

    Seeds Faker from a hash of the original text so the same input always
    produces the same fake output across runs.
    """

    def __init__(self, locale: str = "en_IN"):
        self._cache: Dict[Tuple[str, str], str] = {}
        self._locale = locale
        self._name_cache: Dict[str, Tuple[str, str]] = {}  # original_name → (fake_first, fake_last)

    def _seed_from_text(self, text: str) -> int:
        """Derive a deterministic seed from text."""
        return int(hashlib.sha256(text.lower().strip().encode()).hexdigest()[:8], 16)

    def _get_faker(self, text: str) -> Faker:
        """Create a seeded Faker instance for deterministic output."""
        fake = Faker(self._locale)
        fake.seed_instance(self._seed_from_text(text))
        return fake

    def get_fake(self, entity_type: str, original_text: str) -> str:
        """
        Get a fake replacement for the given entity.

        Returns the cached value if this (entity_type, original_text) pair
        has been seen before, otherwise generates and caches a new one.
        Guarantees the fake value differs from the original.
        """
        key = (entity_type, original_text.strip())
        if key in self._cache:
            return self._cache[key]

        fake_value = self._generate(entity_type, original_text)

        # Ensure the fake value is actually different from the original
        attempts = 0
        while fake_value.strip().lower() == original_text.strip().lower() and attempts < 5:
            # Re-seed with a modified hash to get a different value
            modified = original_text + str(attempts)
            fake = self._get_faker(modified)
            fake_value = self._generate_with_faker(entity_type, modified, fake)
            attempts += 1

        self._cache[key] = fake_value
        return fake_value

    def _generate(self, entity_type: str, original_text: str) -> str:
        """Generate a fake value based on entity type."""
        fake = self._get_faker(original_text)
        return self._generate_with_faker(entity_type, original_text, fake)

    def _generate_with_faker(self, entity_type: str, original_text: str, fake: Faker) -> str:
        """Generate a fake value using a provided Faker instance."""
        generators = {
            "PERSON": self._fake_person,
            "EMAIL_ADDRESS": self._fake_email,
            "PHONE_NUMBER": self._fake_phone,
            "DATE_OF_BIRTH": self._fake_dob,
            "DATE_TIME": self._fake_date,
            "CREDIT_CARD": self._fake_credit_card,
            "US_SSN": self._fake_ssn,
            "IP_ADDRESS": self._fake_ip,
            "NRP": self._fake_nrp,
            "LOCATION": self._fake_location,
            "GPE": self._fake_location,
            "LOC": self._fake_location,
            "ORG": self._fake_org,
            "ADDRESS": self._fake_address,
            "IN_PAN": self._fake_pan,
            "IN_AADHAAR": self._fake_aadhaar,
            "IN_DIN": self._fake_din,
            "URL": self._fake_url,
            "MEDICAL_LICENSE": self._fake_medical_license,
        }

        generator = generators.get(entity_type, self._fake_generic)
        return generator(fake, original_text)

    def _fake_person(self, fake: Faker, original: str) -> str:
        """Generate a fake person name and cache the components for email derivation."""
        first = fake.first_name()
        last = fake.last_name()
        self._name_cache[original.strip().lower()] = (first, last)
        return f"{first} {last}"

    def _fake_email(self, fake: Faker, original: str) -> str:
        """
        Generate a fake email. If we've already generated a fake name for
        someone, derive the email from that name for consistency.
        """
        # Try to find if the local part matches a known person name
        local_part = original.split("@")[0].lower()
        for orig_name, (first, last) in self._name_cache.items():
            # Check if the email local part relates to a known name
            name_parts = orig_name.split()
            if any(part in local_part for part in name_parts):
                domain = fake.free_email_domain()
                return f"{first.lower()}.{last.lower()}@{domain}"

        return fake.email()

    def _fake_phone(self, fake: Faker, original: str) -> str:
        """Generate a fake phone number preserving format hints."""
        # Preserve +91 prefix for Indian numbers
        if original.strip().startswith("+91"):
            digits = fake.numerify("##########")
            # Ensure first digit is 6-9 (valid Indian mobile)
            first = fake.random_element(["6", "7", "8", "9"])
            return f"+91 {first}{digits[1:5]} {digits[5:]}"
        elif original.strip().startswith("+"):
            return fake.phone_number()
        else:
            return fake.numerify("##########")

    def _fake_dob(self, fake: Faker, original: str) -> str:
        """Generate a fake date of birth in a similar format."""
        dob = fake.date_of_birth(minimum_age=18, maximum_age=75)
        # Try to match the original format
        if "/" in original:
            return dob.strftime("%d/%m/%Y")
        elif "-" in original and len(original.split("-")[0]) <= 2:
            return dob.strftime("%d-%m-%Y")
        elif "," in original:
            return dob.strftime("%B %d, %Y")
        else:
            return dob.strftime("%d %B %Y")

    def _fake_credit_card(self, fake: Faker, original: str) -> str:
        return fake.credit_card_number()

    def _fake_ssn(self, fake: Faker, original: str) -> str:
        return fake.ssn()

    def _fake_ip(self, fake: Faker, original: str) -> str:
        if ":" in original:
            return fake.ipv6()
        return fake.ipv4()

    def _fake_nrp(self, fake: Faker, original: str) -> str:
        return fake.country()

    def _fake_location(self, fake: Faker, original: str) -> str:
        return fake.city()

    def _fake_org(self, fake: Faker, original: str) -> str:
        return fake.company()

    def _fake_address(self, fake: Faker, original: str) -> str:
        return fake.address().replace("\n", ", ")

    def _fake_pan(self, fake: Faker, original: str) -> str:
        """Generate a fake Indian PAN number."""
        letters1 = "".join(fake.random_letters(length=3)).upper()
        type_char = original[3] if len(original) > 3 else "P"
        letter2 = fake.random_uppercase_letter()
        digits = fake.numerify("####")
        check = fake.random_uppercase_letter()
        return f"{letters1}{type_char}{letter2}{digits}{check}"

    def _fake_aadhaar(self, fake: Faker, original: str) -> str:
        """Generate a fake Aadhaar number preserving format."""
        first = fake.random_element(["2", "3", "4", "5", "6", "7", "8", "9"])
        rest = fake.numerify("###########")
        digits = first + rest[:11]
        if " " in original:
            return f"{digits[:4]} {digits[4:8]} {digits[8:12]}"
        elif "-" in original:
            return f"{digits[:4]}-{digits[4:8]}-{digits[8:12]}"
        return digits

    def _fake_din(self, fake: Faker, original: str) -> str:
        """Generate a fake DIN (8-digit number)."""
        return fake.numerify("########")

    def _fake_date(self, fake: Faker, original: str) -> str:
        """Generate a fake date/datetime preserving format hints."""
        d = fake.date_between(start_date="-30y", end_date="today")
        # Try to match the original format
        if "," in original and any(m in original for m in [
            "January", "February", "March", "April", "May", "June",
            "July", "August", "September", "October", "November", "December"
        ]):
            return d.strftime("%B %d, %Y")
        elif "/" in original:
            return d.strftime("%d/%m/%Y")
        elif "-" in original and len(original) > 6:
            return d.strftime("%Y-%m-%d")
        elif len(original) == 4 and original.isdigit():
            # Standalone year
            return str(fake.random_int(min=1990, max=2025))
        else:
            return d.strftime("%B %d, %Y")

    def _fake_url(self, fake: Faker, original: str) -> str:
        """Generate a fake URL."""
        return fake.url()

    def _fake_medical_license(self, fake: Faker, original: str) -> str:
        """Generate a fake medical license number."""
        return fake.bothify("ML-####-??").upper()

    def _fake_generic(self, fake: Faker, original: str) -> str:
        """Fallback: generate a placeholder for unknown entity types."""
        return f"[REDACTED-{len(original)}]"
