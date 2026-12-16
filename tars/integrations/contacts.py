"""The people TARS can call or message: ``<tars_home>/contacts.json``.

Windows gives other apps no access to Phone Link's or Google's address book,
so TARS keeps its own small one. Fill it by voice ("save Ravi's number as
98765 43210"), by importing a .vcf export (Google Contacts > Export > vCard,
or the phone's Contacts app), or by editing the JSON file.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from tars.config.paths import tars_home
from tars.config.settings import get_settings
from tars.memory.storage import read_json, write_json


@dataclass
class Contact:
    name: str
    phone: str = ""
    email: str = ""
    telegram: str = ""                 # @username
    aliases: list[str] = field(default_factory=list)

    def label(self) -> str:
        bits = [b for b in (self.phone, self.email, f"@{self.telegram}" if self.telegram else "")
                if b and b != self.name]
        return f"{self.name} ({', '.join(bits)})" if bits else self.name


def normalize_phone(raw: str, country_code: str | None = None) -> str:
    """'098765 43210' → '+919876543210'. Empty string when it isn't a plausible number."""
    raw = (raw or "").strip()
    plus = raw.startswith("+") or raw.startswith("00")
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("00"):
        digits = digits[2:]
    if not plus:
        cc = re.sub(r"\D", "", country_code if country_code is not None
                    else str(get_settings().get("default_country_code") or ""))
        if len(digits) == 11 and digits.startswith("0"):
            digits = digits[1:]
        if len(digits) == 10 and cc:
            digits = cc + digits
    return f"+{digits}" if 8 <= len(digits) <= 15 else ""


class ContactBook:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path

    @property
    def path(self) -> Path:
        return self._path or tars_home() / "contacts.json"

    def all(self) -> list[Contact]:
        data = read_json(self.path, {})
        items = data.get("contacts", []) if isinstance(data, dict) else []
        out = []
        for item in items:
            if isinstance(item, dict) and item.get("name"):
                out.append(Contact(**{k: v for k, v in item.items() if k in Contact.__dataclass_fields__}))
        return out

    def _save(self, contacts: list[Contact]) -> None:
        write_json(self.path, {"contacts": [asdict(c) for c in sorted(contacts, key=lambda c: c.name.lower())]})

    def find(self, name: str) -> list[Contact]:
        """Best matches for a spoken name: exact or alias first, then first names, then close spellings."""
        query = " ".join(re.sub(r"[^\w\s@.+]", " ", name.lower()).split())
        query = re.sub(r"^(my |the )", "", query).removesuffix("'s").strip()
        contacts = self.all()
        if not query:
            return []
        exact = [c for c in contacts if query in ([c.name.lower()] + [a.lower() for a in c.aliases])]
        if exact:
            return exact
        first = [c for c in contacts if c.name.lower().split()[0] == query or c.name.lower().startswith(query + " ")]
        if first:
            return first
        names = {c.name.lower(): c for c in contacts}
        for alias_owner in contacts:
            for a in alias_owner.aliases:
                names.setdefault(a.lower(), alias_owner)
        close = difflib.get_close_matches(query, list(names), n=3, cutoff=0.8)
        seen, result = set(), []
        for n in close:
            c = names[n]
            if c.name not in seen:
                seen.add(c.name)
                result.append(c)
        return result

    def save(self, name: str, phone: str = "", email: str = "", telegram: str = "",
             alias: str = "") -> tuple[Contact, bool]:
        """Add a contact or update an existing one with the same name. Returns (contact, created)."""
        name = " ".join(name.split()).strip()
        if not name:
            raise ValueError("A contact needs a name.")
        number = normalize_phone(phone) if phone else ""
        if phone and not number:
            raise ValueError(f"'{phone}' doesn't look like a phone number.")
        if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email.strip()):
            raise ValueError(f"'{email}' doesn't look like an email address.")
        contacts = self.all()
        existing = next((c for c in contacts if c.name.lower() == name.lower()), None)
        created = existing is None
        contact = existing or Contact(name=name)
        if number:
            contact.phone = number
        if email:
            contact.email = email.strip()
        if telegram:
            contact.telegram = telegram.strip().lstrip("@")
        if alias and alias.lower() not in (a.lower() for a in contact.aliases):
            contact.aliases.append(alias.strip())
        if created:
            contacts.append(contact)
        self._save(contacts)
        return contact, created

    def remove(self, name: str) -> bool:
        contacts = self.all()
        keep = [c for c in contacts if c.name.lower() != name.strip().lower()]
        if len(keep) == len(contacts):
            return False
        self._save(keep)
        return True

    def import_vcf(self, path: Path) -> int:
        """Merge a vCard export. Returns how many contacts were added or updated."""
        text = Path(path).read_text(encoding="utf-8", errors="replace")
        text = re.sub(r"\r?\n[ \t]", "", text)          # unfold continuation lines
        count = 0
        for card in re.findall(r"BEGIN:VCARD(.*?)END:VCARD", text, re.S | re.I):
            fields: dict[str, list[str]] = {}
            for line in card.splitlines():
                if ":" not in line:
                    continue
                key, value = line.split(":", 1)
                fields.setdefault(key.split(";")[0].upper(), []).append(value.strip())
            name = (fields.get("FN") or [""])[0]
            if not name and fields.get("N"):
                parts = [p for p in fields["N"][0].split(";") if p]
                name = " ".join(reversed(parts[:2]))
            phone = next((normalize_phone(p) for p in fields.get("TEL", []) if normalize_phone(p)), "")
            email = (fields.get("EMAIL") or [""])[0]
            if name and (phone or email):
                try:
                    self.save(name, phone=phone, email=email)
                    count += 1
                except ValueError:
                    continue
        return count
