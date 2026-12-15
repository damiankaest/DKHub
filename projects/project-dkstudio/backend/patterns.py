"""Versioned editorial defaults, not normative durations or scientific classifications."""

VERSION = "1.1"
PROFILE = dict(humor=80, staging=20, planning=20, cinematic=85, irony=85, storytelling=65)

# Principle -> (when, rationale)
KNOWLEDGE = {
    "Dramaturgie": ("Einstieg", "Ein sichtbares Ziel gibt den folgenden Bildern eine Richtung."),
    "Visuelles Erzählen": ("Handlung", "Eine sichtbare Veränderung erspart eine Beschreibung."),
    "Einstellungsgröße": ("Orientierung", "Die Totale zeigt, wie die Teile räumlich zusammenhängen."),
    "Perspektive": ("Vorgang", "Der Blick von oben macht die Anordnung auf einer Fläche lesbar."),
    "Bewegung": ("Enthüllung", "Eine ruhige Fahrt lenkt den Blick vom Detail aufs Ganze."),
    "Komposition": ("Erklärung", "Freiraum in Blickrichtung verbindet Gesicht und Motiv."),
    "Licht": ("Detail", "Seitliches Licht hebt die Struktur einer Oberfläche hervor."),
    "Ton": ("Erklärung", "Ein nahes Mikrofon hält die Stimme über dem Raumgeräusch."),
    "Kontinuität": ("Anschluss", "Dieselbe Bewegungsrichtung verbindet verschiedene Blickwinkel."),
    "Montage": ("Zeitsprung", "Unterschiedliche Zwischenstände verdichten einen langen Ablauf."),
    "B-Roll": ("Zusatzbild", "Ein Detail über laufendem Ton zeigt genau das Besprochene."),
    "Dokumentation": ("Reaktion", "Eine echte Beobachtung bewahrt den persönlichen Blick."),
    "Tempo": ("Pause", "Ein ruhiger Moment gibt Zeit, eine Veränderung zu erkennen."),
    "Spannung": ("Test", "Das offene Ergebnis einer echten Frage trägt bis zur Beobachtung."),
    "Vergleich": ("Verlauf", "Gleicher Ausschnitt und gleiches Licht machen Unterschiede sichtbar."),
}

# Label, task, framing, position, angle, movement, mode, cut, principles
SHOTS = {
    "intro": ("Einstieg", "Zeige dein Motiv und nenne auf Wunsch dein Ziel in eigenen Worten.",
              "Halbnah", "Eine Armlänge vor dir", "Augenhöhe", "Fest", "Talking Head · Blick in die Kamera", 12, "Dramaturgie|Ton"),
    "wide": ("Ort zeigen", "Zeige Motiv und Umgebung zusammen. Lass das Bild ruhig stehen.",
             "Totale", "Am Rand des Ortes", "Gerade", "Fest", "Echtzeit", 7, "Einstellungsgröße"),
    "before": ("Ausgangszustand", "Vor der Veränderung filmen. Ist sie vorbei, nur vorhandene Bilder verwenden.",
               "Totale", "Markierter Standpunkt", "Augenhöhe", "Fest", "Echtzeit", 9, "Vergleich"),
    "action": ("Ablauf", "Halte eine echte Handlung von Anfang bis Ende im Bild, falls sie noch ansteht.",
               "Halbtotale", "Seitlich mit Platz für die Bewegung", "Leicht erhöht", "Fest", "Echtzeit", 22, "Visuelles Erzählen|Kontinuität"),
    "detail": ("Detail", "Zeige eine einzelne sichtbare Veränderung aus der Nähe. Halte den Fokus darauf.",
               "Detailaufnahme", "Nah am Motiv", "Schräg von der Seite", "Fest", "B-Roll · Zusatzbild, bei schneller Bewegung optional Zeitlupe", 5, "Licht|B-Roll"),
    "connect": ("Anschluss", "Zeige den Zwischenstand und die Lage der Beteiligten oder Gegenstände.",
                "Nahaufnahme", "Über dem Motiv", "Overhead · senkrecht nach unten", "Fest", "Echtzeit", 5, "Perspektive|Kontinuität"),
    "explain": ("Kurz erklären", "Erkläre nur das, was im Bild unklar bleibt.",
                "Halbnah", "Vor dir auf einem Stativ", "Augenhöhe", "Fest", "Echtzeit", 18, "Komposition|Ton"),
    "problem": ("Offene Frage", "Zeige nur eine tatsächlich sichtbare Schwierigkeit und ggf. deinen eigenen Umgang damit.",
                "Nahaufnahme", "Neben dir", "Über die Schulter", "Fest", "Echtzeit", 14, "Dokumentation|Spannung"),
    "progress": ("Fortschritt", "Dokumentiere den heutigen Stand. Notiere Abstand, Höhe und Licht für das nächste Mal.",
                 "Totale", "Markierter Standpunkt", "Augenhöhe", "Fest", "Echtzeit", 20, "Vergleich|Montage"),
    "montage": ("Zwischenstände", "Verdichte einen längeren Abschnitt aus derselben Perspektive.",
                "Halbtotale", "Seitlich auf Stativ", "Gerade", "Fest", "Zeitraffer", 8, "Montage"),
    "test": ("Beobachtung", "Zeige einen echten Versuch samt beobachtbarem Ausgang, unabhängig vom Erfolg.",
             "Nahaufnahme", "Dein Blickpunkt", "POV · aus deinen Augen", "Ruhig mitführen", "Echtzeit", 20, "Spannung"),
    "after": ("Vergleich", "Zeige den neuesten Stand aus der ursprünglichen Position.",
              "Totale", "Markierter Standpunkt", "Augenhöhe", "Fest", "Echtzeit", 10, "Vergleich|Tempo"),
    "reveal": ("Stand präsentieren", "Zeige den erreichten Stand, sobald er sichtbar ist.",
               "Halbtotale", "Vor dem Motiv", "Gerade", "Langsame Kamerafahrt zurück", "Echtzeit", 12, "Bewegung|Tempo"),
    "reaction": ("Rückblick", "Halte deine eigene Einschätzung fest, ohne Reaktionen nachzustellen.",
                 "Nahaufnahme", "Vor deinem Gesicht", "Augenhöhe", "Fest", "Echtzeit", 15, "Dokumentation|Ton"),
    "archive": ("Rückschau", "Ordne vorhandene Bilder zu. Falls sie fehlen, zeige nur heutige Spuren.",
                "Nahaufnahme", "Neben dem Motiv", "Gerade", "Fest", "Archiv oder heutige Aufnahme", 10, "Dokumentation"),
}

# Optional roles carry '?'. Internal pattern names are stable identifiers.
PATTERNS = {
    "Establishing": ["intro", "wide?"],
    "Process": ["action", "detail?", "connect?"],
    "Explanation": ["explain"],
    "Problem-Solution": ["problem", "explain?"],
    "Before-After": ["before"],
    "Progress": ["progress"],
    "Reveal": ["reveal"],
    "Montage": ["montage?"],
    "Reaction": ["reaction?"],
    "Comparison": ["after"],
    "Function-Test": ["test"],
    "Learning-Journey": ["action", "detail?"],
    "Continuity": ["connect"],
    "Archive": ["archive"],
}

# Weighted feature matches and narrative stages. Order breaks ties.
STORIES = {
    "Lernreise": ({"learning": 5, "long": 3}, ["Start", "Üben", "Verlauf", "Anwendung", "Reflexion"]),
    "Entwicklung": ({"long": 6}, ["Start", "Prozess", "Verlauf", "Bilanz"]),
    "Experiment": ({"experiment": 6}, ["Frage", "Versuch", "Beobachtung", "Erkenntnis"]),
    "Prototyp": ({"test": 5}, ["Idee", "Umsetzung", "Funktionstest", "Ergebnis"]),
    "Veränderung": ({"change": 4}, ["Ausgangslage", "Veränderung", "Vergleich"]),
    "Problem und Ansatz": ({"problem": 5}, ["Ausgangslage", "Ansatz", "Umsetzung", "Ergebnis"]),
    "Prozess": ({"process": 3}, ["Start", "Vorbereitung", "Prozess", "Ergebnis"]),
    "Beobachtung": ({"observe": 1}, ["Start", "Beobachten", "Bilanz"]),
}
