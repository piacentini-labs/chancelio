"""Composants Tkinter réutilisables : style, tableaux triables, formulaires, notifications."""
from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
import webbrowser
from tkinter import messagebox, ttk

from ..outils import format_date_fr, format_euros, jours_restants, valider_url

COULEURS = {
    "fond": "#f4f6fa", "carte": "#ffffff", "texte": "#1f2937", "doux": "#6b7280", "accent": "#2563eb",
    "accent_fonce": "#1d4ed8", "vert": "#15803d", "orange": "#c2410c", "rouge": "#b91c1c", "bordure": "#d9dee8",
    "urgent_fond": "#fde8e8", "auto_fond": "#e7f6ec", "gris_fond": "#f0f0f0", "nouveau_fond": "#e8f0fe",
}
POLICE = ("Segoe UI", 10)
POLICE_GRAS = ("Segoe UI", 10, "bold")
POLICE_TITRE = ("Segoe UI", 14, "bold")
POLICE_KPI = ("Segoe UI", 20, "bold")

LIBELLES = {
    "categorie": {"automatisable": "Automatisation autorisée", "manuel": "Manuel", "a_verifier": "À vérifier"},
    "statut": {"actif": "Actif", "expire": "Expiré", "termine": "Terminé", "inaccessible": "Inaccessible",
               "non_eligible": "Non éligible"},
    "participation": {"en_attente": "En attente", "confirmee": "Confirmée", "gagnee": "Gagnée", "perdue": "Perdue",
                      "annulee": "Annulée", "a_verifier": "À vérifier", "echec": "Échec"},
    "lot": {"a_recevoir": "À recevoir", "recu": "Reçu", "a_vendre": "À vendre", "en_vente": "En vente",
            "vendu": "Vendu", "conserve": "Conservé"},
    "automatisation": {"autorisee": "Autorisée (explicitement)", "interdite": "Interdite", "ambigue": "Ambiguë",
                       "inconnue": "Inconnue"},
    "tri": {"oui": "Oui", "non": "Non", "inconnu": "Inconnu"},
    "mode": {"formulaire": "Formulaire web", "reseau_social": "Réseau social", "email": "E-mail", "sms": "SMS",
             "courrier": "Courrier", "inconnu": "Inconnu"},
    "periode": {"total": "au total", "jour": "par jour", "semaine": "par semaine"},
    "priorite": {1: "Haute", 2: "Normale", 3: "Basse"},
}


def libelle(groupe: str, valeur) -> str:
    return LIBELLES.get(groupe, {}).get(valeur, "" if valeur is None else str(valeur))


def cle_depuis_libelle(groupe: str, texte: str):
    for k, v in LIBELLES.get(groupe, {}).items():
        if v == texte:
            return k
    return texte


def appliquer_style(racine: tk.Tk):
    style = ttk.Style(racine)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    c = COULEURS
    racine.configure(bg=c["fond"])
    # Polices nommées (une option globale *Font écraserait les polices des styles ttk)
    for nom in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkFixedFont"):
        try:
            tkfont.nametofont(nom).configure(family=POLICE[0], size=POLICE[1])
        except tk.TclError:
            pass
    style.configure(".", background=c["fond"], foreground=c["texte"], font=POLICE)
    style.configure("TFrame", background=c["fond"])
    style.configure("Carte.TFrame", background=c["carte"], relief="solid", borderwidth=1)
    style.configure("TLabel", background=c["fond"], foreground=c["texte"])
    style.configure("Carte.TLabel", background=c["carte"])
    style.configure("Doux.TLabel", foreground=c["doux"])
    style.configure("CarteDoux.TLabel", background=c["carte"], foreground=c["doux"])
    style.configure("Titre.TLabel", font=POLICE_TITRE)
    style.configure("KPI.TLabel", background=c["carte"], font=POLICE_KPI, foreground=c["accent"])
    style.configure("KPIVert.TLabel", background=c["carte"], font=POLICE_KPI, foreground=c["vert"])
    style.configure("TNotebook", background=c["fond"], borderwidth=0)
    style.configure("TNotebook.Tab", padding=(14, 7), font=POLICE_GRAS)
    style.map("TNotebook.Tab", background=[("selected", c["carte"])], foreground=[("selected", c["accent"])])
    style.configure("TButton", padding=(10, 5))
    style.configure("Accent.TButton", background=c["accent"], foreground="white", font=POLICE_GRAS)
    style.map("Accent.TButton", background=[("active", c["accent_fonce"]), ("disabled", "#9db7f0")])
    style.configure("Danger.TButton", background=c["rouge"], foreground="white", font=POLICE_GRAS)
    style.map("Danger.TButton", background=[("active", "#991b1b")])
    style.configure("Succes.TButton", background=c["vert"], foreground="white", font=POLICE_GRAS)
    style.map("Succes.TButton", background=[("active", "#166534")])
    hauteur_ligne = int(tkfont.Font(family=POLICE[0], size=POLICE[1]).metrics("linespace") * 1.45)
    style.configure("Treeview", rowheight=hauteur_ligne, background="white", fieldbackground="white", font=POLICE)
    style.configure("Treeview.Heading", font=POLICE_GRAS, padding=(4, 4))
    style.map("Treeview", background=[("selected", "#cfe0ff")], foreground=[("selected", c["texte"])])
    style.configure("TLabelframe", background=c["fond"])
    style.configure("TLabelframe.Label", font=POLICE_GRAS, background=c["fond"])
    style.configure("Statut.TLabel", background="#e5e9f2", padding=(8, 3))
    style.configure("Arret.TLabel", background=c["rouge"], foreground="white", font=POLICE_GRAS, padding=(8, 3))


class Tableau(ttk.Frame):
    """Treeview avec barres de défilement, tri par colonne et identifiants de lignes."""

    def __init__(self, parent, colonnes: list[tuple[str, str, int]], hauteur: int = 12, selection="browse", **kw):
        super().__init__(parent, **kw)
        self.colonnes = colonnes
        self.arbre = ttk.Treeview(self, columns=[c[0] for c in colonnes], show="headings", height=hauteur,
                                  selectmode=selection)
        for cle, titre, largeur in colonnes:
            self.arbre.heading(cle, text=titre, command=lambda k=cle: self.trier(k))
            self.arbre.column(cle, width=largeur, minwidth=40, stretch=largeur >= 200,
                              anchor="e" if cle in ("valeur", "score", "montant", "prix", "net", "jours", "nb") else "w")
        sy = ttk.Scrollbar(self, orient="vertical", command=self.arbre.yview)
        sx = ttk.Scrollbar(self, orient="horizontal", command=self.arbre.xview)
        self.arbre.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.arbre.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self._tri_inverse: dict[str, bool] = {}
        self.arbre.tag_configure("urgent", background=COULEURS["urgent_fond"])
        self.arbre.tag_configure("auto", background=COULEURS["auto_fond"])
        self.arbre.tag_configure("gris", background=COULEURS["gris_fond"], foreground=COULEURS["doux"])
        self.arbre.tag_configure("nouveau", background=COULEURS["nouveau_fond"])

    def remplir(self, lignes: list[tuple[str, tuple, tuple]]):
        """lignes : (iid, valeurs, tags)."""
        selection = self.selection()
        self.arbre.delete(*self.arbre.get_children())
        for iid, valeurs, tags in lignes:
            self.arbre.insert("", "end", iid=str(iid), values=[("" if v is None else v) for v in valeurs], tags=tags)
        for s in selection:
            if self.arbre.exists(s):
                self.arbre.selection_add(s)

    def selection(self) -> list[str]:
        return list(self.arbre.selection())

    def id_selectionne(self) -> int | None:
        s = self.arbre.selection()
        return int(s[0]) if s else None

    def ids_selectionnes(self) -> list[int]:
        return [int(s) for s in self.arbre.selection()]

    def trier(self, cle: str):
        inverse = self._tri_inverse.get(cle, False)
        lignes = [(self.arbre.set(i, cle), i) for i in self.arbre.get_children("")]

        def cle_tri(x):
            v = x[0]
            brut = v.replace("€", "").replace(" ", "").replace(" ", "").replace(",", ".")
            try:
                return (0, float(brut), "")
            except ValueError:
                pass
            if len(v) == 10 and v[2] == "/" and v[5] == "/":
                return (1, 0, v[6:] + v[3:5] + v[:2])
            return (2, 0, v.lower())

        lignes.sort(key=cle_tri, reverse=inverse)
        for idx, (_, i) in enumerate(lignes):
            self.arbre.move(i, "", idx)
        self._tri_inverse[cle] = not inverse

    def lier_double_clic(self, fonction):
        self.arbre.bind("<Double-1>", lambda e: fonction())

    def lier_selection(self, fonction):
        self.arbre.bind("<<TreeviewSelect>>", lambda e: fonction())


class Formulaire(ttk.Frame):
    """Grille de champs libellés. types : texte, multi, liste, case, date, montant, entier."""

    def __init__(self, parent, champs: list[dict], colonnes: int = 1, **kw):
        super().__init__(parent, **kw)
        self.vars: dict[str, tk.Variable] = {}
        self.widgets: dict[str, tk.Widget] = {}
        for i, ch in enumerate(champs):
            ligne, col = divmod(i, colonnes)
            if ch.get("pleine_largeur"):
                pass
            ttk.Label(self, text=ch["libelle"]).grid(row=ligne, column=col * 2, sticky="nw", padx=(0, 6), pady=3)
            typ = ch.get("type", "texte")
            if typ == "case":
                v = tk.BooleanVar(value=bool(ch.get("valeur")))
                w = ttk.Checkbutton(self, variable=v, text=ch.get("texte_case", ""))
            elif typ == "liste":
                v = tk.StringVar(value=ch.get("valeur") or "")
                w = ttk.Combobox(self, textvariable=v, values=ch["options"], state="readonly", width=ch.get("largeur", 30))
            elif typ == "multi":
                v = None
                w = tk.Text(self, height=ch.get("hauteur", 4), width=ch.get("largeur", 50), wrap="word", font=POLICE,
                            relief="solid", borderwidth=1)
                w.insert("1.0", ch.get("valeur") or "")
            else:
                v = tk.StringVar(value="" if ch.get("valeur") is None else str(ch.get("valeur")))
                w = ttk.Entry(self, textvariable=v, width=ch.get("largeur", 40))
            w.grid(row=ligne, column=col * 2 + 1, sticky="we", padx=(0, 14), pady=3)
            if ch.get("aide"):
                w.bind("<Enter>", lambda e, a=ch["aide"]: self._aide(e, a))
            self.vars[ch["cle"]] = v
            self.widgets[ch["cle"]] = w
        for col in range(colonnes):
            self.columnconfigure(col * 2 + 1, weight=1)

    def _aide(self, evt, texte):
        pass

    def valeurs(self) -> dict:
        res = {}
        for cle, v in self.vars.items():
            w = self.widgets[cle]
            if v is None:
                res[cle] = w.get("1.0", "end").strip()
            elif isinstance(v, tk.BooleanVar):
                res[cle] = bool(v.get())
            else:
                res[cle] = v.get().strip()
        return res


class Dialogue(tk.Toplevel):
    """Fenêtre modale avec boutons Valider / Annuler."""

    def __init__(self, parent, titre: str, largeur: int = 640, hauteur: int | None = None):
        super().__init__(parent)
        self.title(titre)
        self.configure(bg=COULEURS["fond"])
        self.transient(parent.winfo_toplevel())
        self.resultat = None
        self.corps = ttk.Frame(self, padding=14)
        self.corps.pack(fill="both", expand=True)
        self.barre = ttk.Frame(self, padding=(14, 0, 14, 12))
        self.barre.pack(fill="x")
        ttk.Button(self.barre, text="Annuler", command=self.destroy).pack(side="right")
        self.bouton_ok = ttk.Button(self.barre, text="Enregistrer", style="Accent.TButton", command=self._valider)
        self.bouton_ok.pack(side="right", padx=8)
        self.bind("<Escape>", lambda e: self.destroy())
        # dimensions données à 100 % : adaptées à l'échelle d'affichage Windows
        echelle = max(1.0, self.winfo_fpixels("1i") / 96)
        largeur = min(int(largeur * echelle), self.winfo_screenwidth() - 40)
        if hauteur:
            hauteur = min(int(hauteur * echelle), self.winfo_screenheight() - 100)
        self.geometry(f"{largeur}x{hauteur}" if hauteur else f"{largeur}x10")
        self._hauteur_auto = hauteur is None

    def afficher(self):
        self.update_idletasks()
        if self._hauteur_auto:
            h = min(self.winfo_screenheight() - 120, self.corps.winfo_reqheight() + self.barre.winfo_reqheight() + 10)
            self.geometry(f"{self.winfo_width()}x{h}")
        parent = self.master.winfo_toplevel()
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - self.winfo_width()) // 2)
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - self.winfo_height()) // 3)
        self.geometry(f"+{x}+{y}")
        self.grab_set()
        self.focus_set()
        self.wait_window()
        return self.resultat

    def _valider(self):
        try:
            self.resultat = self.valider()
        except Exception as e:  # message clair, la fenêtre reste ouverte
            messagebox.showerror("Saisie à corriger", str(e), parent=self)
            return
        if self.resultat is not None:
            self.destroy()

    def valider(self):
        return True


class Notification(tk.Toplevel):
    """Petite notification locale en bas à droite de l'écran (disparaît seule)."""

    def __init__(self, racine, titre: str, message: str, duree_ms: int = 6000):
        super().__init__(racine)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        cadre = tk.Frame(self, bg=COULEURS["accent"], padx=2, pady=2)
        cadre.pack(fill="both", expand=True)
        interieur = tk.Frame(cadre, bg="white", padx=14, pady=10)
        interieur.pack(fill="both", expand=True)
        tk.Label(interieur, text=titre, bg="white", fg=COULEURS["accent"], font=POLICE_GRAS, anchor="w").pack(fill="x")
        tk.Label(interieur, text=message, bg="white", fg=COULEURS["texte"], font=POLICE, wraplength=330,
                 justify="left", anchor="w").pack(fill="x")
        self.bind("<Button-1>", lambda e: self.destroy())
        interieur.bind("<Button-1>", lambda e: self.destroy())
        self.update_idletasks()
        l, h = 370, self.winfo_reqheight()
        x = self.winfo_screenwidth() - l - 20
        y = self.winfo_screenheight() - h - 70
        self.geometry(f"{l}x{h}+{x}+{y}")
        self.after(duree_ms, self.destroy)


def ouvrir_url(url: str | None, parent=None):
    if not url:
        messagebox.showinfo("Aucune adresse", "Ce concours n'a pas d'adresse enregistrée.", parent=parent)
        return
    try:
        valider_url(url)
    except ValueError as e:
        messagebox.showerror("Adresse invalide", str(e), parent=parent)
        return
    webbrowser.open(url, new=2)


def texte_jours(date_limite) -> str:
    j = jours_restants(date_limite)
    if j is None:
        return ""
    if j < 0:
        return "expiré"
    if j == 0:
        return "aujourd'hui"
    return f"{j} j"


def euros(v) -> str:
    return format_euros(v) if v not in (None, "") else ""


def date_fr(v) -> str:
    return format_date_fr(v)


def demander_confirmation(parent, titre, message) -> bool:
    return messagebox.askyesno(titre, message, parent=parent)
