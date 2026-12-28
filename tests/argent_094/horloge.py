"""Une horloge que l'essai déplace. Remplace datetime et date dans les modules de l'application, sans rien changer au dépôt."""
import datetime as _dt
import sys

VRAI_DT, VRAIE_D = _dt.datetime, _dt.date
etat = {"decalage": _dt.timedelta(0)}


def maintenant():
    return VRAI_DT.now(_dt.UTC) + etat["decalage"]


class _MetaDT(type):
    def __instancecheck__(cls, o):
        return isinstance(o, VRAI_DT)

    def __subclasscheck__(cls, c):
        return issubclass(c, VRAI_DT)


class FauxDT(VRAI_DT, metaclass=_MetaDT):
    def __new__(cls, *a, **k):
        return VRAI_DT(*a, **k)

    @classmethod
    def now(cls, tz=None):
        m = maintenant()
        return m.astimezone(tz) if tz else m.astimezone().replace(tzinfo=None)

    @classmethod
    def utcnow(cls):
        return maintenant().replace(tzinfo=None)

    @classmethod
    def today(cls):
        return cls.now()


for _nom in ("fromisoformat", "strptime", "combine", "fromtimestamp", "fromordinal"):
    setattr(FauxDT, _nom, staticmethod(getattr(VRAI_DT, _nom)))


class _MetaD(type):
    def __instancecheck__(cls, o):
        return isinstance(o, VRAIE_D)

    def __subclasscheck__(cls, c):
        return issubclass(c, VRAIE_D)


class FausseD(VRAIE_D, metaclass=_MetaD):
    def __new__(cls, *a, **k):
        return VRAIE_D(*a, **k)

    @classmethod
    def today(cls):
        return FauxDT.now().date()


for _nom in ("fromisoformat", "fromtimestamp", "fromordinal"):
    setattr(FausseD, _nom, staticmethod(getattr(VRAIE_D, _nom)))


def installer(monkeypatch):
    etat["decalage"] = _dt.timedelta(0)
    for nom, module in list(sys.modules.items()):
        if not nom.startswith("app.") or module is None:
            continue
        for attribut, valeur in list(vars(module).items()):
            if valeur is VRAI_DT:
                monkeypatch.setattr(module, attribut, FauxDT)
            elif valeur is VRAIE_D:
                monkeypatch.setattr(module, attribut, FausseD)
    monkeypatch.setattr(_dt, "datetime", FauxDT)
    monkeypatch.setattr(_dt, "date", FausseD)


def regler(annee, mois, jour, heure=10, minute=0):
    from zoneinfo import ZoneInfo

    voulu = VRAI_DT(annee, mois, jour, heure, minute, tzinfo=ZoneInfo("Europe/Paris"))
    etat["decalage"] = voulu - VRAI_DT.now(_dt.UTC)


def avancer(jours=0, heures=0):
    etat["decalage"] += _dt.timedelta(days=jours, hours=heures)


def aujourdhui():
    from zoneinfo import ZoneInfo

    return maintenant().astimezone(ZoneInfo("Europe/Paris")).date()
