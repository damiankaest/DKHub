"""Editorial defaults for filming real subjects, independent of the project category."""
import re


def subject(text):
    return text.split(" · ", 1)[-1].strip(" .-")[:100]


def context_questions(sources, target, total):
    questions = []
    if len(sources) == 1 and len(subject(sources[0]).split()) < 9:
        questions += ["Was ist bereits zu sehen und was soll sich verändern?",
                      "Welche Schritte planst du konkret, welche sind schon vorbei?",
                      "Woran möchtest du das Ergebnis zeigen?"]
    elif target > total * 1.15:
        questions.append("Welche weiteren Schritte oder Entscheidungen möchtest du dokumentieren?")
    return questions


def identify(text):
    return re.split(r"\s+(?:in der|im|am|auf dem|auf der|für die|für den)\s+", text, maxsplit=1, flags=re.I)[0][:55]


def short_title(topic):
    text = re.sub(r"^(?:(?:ich|wir) (?:will|wollen|möchte|möchten|plane|planen|werde|werden) |(?:dann|danach|anschließend) )", "", topic, flags=re.I)
    return text[:1].upper() + text[1:55]


def contextualize(q, text, film):
    topic = short_title(subject(text))
    focus = identify(film)
    role = q.guidance.function
    # Short UI titles. Full evidence stays in the scene and analysis.
    name, task = {
        "Einstieg": ("Dein Ziel im Bild", f"„{focus}“ – beginne mit dem heutigen Stand. Zeige im Bild, was dir daran wichtig ist. Sprich nur über dein eigenes Ziel."),
        "Ort zeigen": ("Der Schauplatz", f"Such für „{film}“ einen Blick vom Rand aus. Nimm die Umgebung mit ins Bild und lass den Blick auf dem entscheidenden Bereich ruhen."),
        "Ausgangszustand": ("Vor der Veränderung", f"Halte bei „{film}“ den Ausgangszustand fest, solange er sichtbar ist. Markiere Kamerahöhe und Abstand. Ist er vorbei, nutze Archivbilder."),
        "Ablauf": (f"Ablauf · {topic}", f"„{topic}“ – wenn dieser Schritt ansteht, filme ihn seitlich ohne Unterbrechung. Beginne vor der ersten Bewegung und bleibe bis zum sichtbaren Zwischenstand dabei."),
        "Detail": (f"Im Detail · {topic}", f"„{topic}“ – rücke so nah an die entscheidende Stelle, dass die kleinste sichtbare Veränderung erkennbar wird. Halte den Fokus dort, auch wenn sich etwas bewegt."),
        "Anschluss": (f"Zwischenstand · {topic}", f"„{topic}“ – zeige den aktuellen Stand von oben oder leicht erhöht. Lass eine feste Bildkante als Orientierung für die nächste Einstellung stehen."),
        "Kurz erklären": (f"Die Entscheidung · {topic}", f"„{topic}“ – zeige auf das entscheidende Detail. Erläutere in eigenen Worten nur, was am Bild allein unklar bleibt. Lass eine Pause für den Schnitt."),
        "Offene Frage": ("Die echte Schwierigkeit", f"„{topic}“ – falls die beschriebene Schwierigkeit noch sichtbar ist, zeige ihre Auswirkung im Nahbild. Spiele keinen Fehler nach."),
        "Fortschritt": ("Heute im Vergleich", f"„{focus}“ – wiederhole die erste Einstellung vom markierten Standort. Halte je Termin Abstand, Tageszeit und sichtbare Unterschiede fest."),
        "Zwischenstände": ("Zeit sichtbar machen", f"„{focus}“ – wenn ein längerer Abschnitt bevorsteht, filme ihn aus fester Position im Zeitraffer. Nimm zentrale Momente in Echtzeit auf."),
        "Beobachtung": ("Was zeigt der Versuch?", f"„{focus}“ – falls ein Versuch vorgesehen ist, halte Auslöser und tatsächlich sichtbare Wirkung in derselben Einstellung. Warte den Ausgang ab."),
        "Vergleich": ("Derselbe Blick, neuer Stand", f"„{focus}“ – stelle Kamera und Licht wie beim ersten Bild ein. Zeige den aktuellen Zustand, auch wenn das Vorhaben noch läuft."),
        "Stand präsentieren": (f"{focus} im Ganzen", f"„{film}“ – beginne bei einem charakteristischen Detail des heutigen Stands. Ziehe die Kamera langsam zurück, bis die Umgebung den Maßstab erkennen lässt."),
        "Rückblick": ("Was bleibt dir im Kopf?", f"Bleibe bei „{focus}“ im Bild. Halte deine eigene Einschätzung zum heutigen Stand fest, ohne Erfolg oder Probleme vorwegzunehmen."),
        "Rückschau": (f"Aus dem Archiv · {topic}", f"„{topic}“ liegt zurück. Ordne vorhandene Bilder zu oder zeige heutige Spuren. Stelle den Vorgang nicht nach."),
    }[role]
    q.title = name
    q.guidance.task = task[:300]


def refine(acts, film, sources, shot, sparse):
    film = film[:85]
    focus = identify(film)
    first, last = acts[0], acts[-1]
    first.title = f"Die Idee hinter „{focus}“"
    last.title = f"Der heutige Stand von „{focus}“"
    for act in acts[1:-1]:
        if not act.scenes:
            continue
        topic = short_title(subject(act.scenes[0].title))
        if act.title in ("Prozess", "Umsetzung", "Veränderung", "Üben", "Versuch", "Beobachten"):
            act.title = topic if len(act.scenes) == 1 else f"Von „{topic[:44]}“ bis „{short_title(subject(act.scenes[-1].title))[:44]}“"
        elif act.title == "Vorbereitung":
            act.title = f"Der Ausgangspunkt für „{focus}“"
        else:
            act.title = f"{act.title} · {focus}"
    for act in acts:
        for scene in act.scenes:
            for q in scene.quests:
                contextualize(q, scene.title, film)

    if sparse:
        # A title alone does not establish a build, a test or even a change.
        middle = acts[1]
        middle.title = f"Dein Blick auf {focus}"
        middle.purpose = "Halte fest, was du heute wirklich zeigen kannst."
        scene = middle.scenes[0]
        scene.quests = []
        for pattern, role, name, task in [
            ("Explanation", "explain", "Worum es dir geht", f"Stelle dich für „{film}“ an den Ort, den du zeigen möchtest. Erläutere, was dich daran interessiert. Lass Platz neben dir für den Blick aufs Motiv."),
            ("Process", "action", "Aus deiner Perspektive", f"Nimm für „{film}“ deinen eigenen Blickwinkel ein. Folge langsam mit der Kamera der Stelle, auf die du die Aufmerksamkeit lenken möchtest."),
            ("Process", "detail?", "Ein prägendes Detail", f"Suche für „{focus}“ ein bereits sichtbares Detail. Fülle das Bild damit, halte die Kamera still und nutze seitliches Licht. Dieses Bild kann über deiner Erklärung liegen."),
            ("Continuity", "connect", "Größenverhältnisse", f"„{film}“ – zeige das Verhältnis zwischen Motiv und Umgebung aus erhöhter Position. Lass einen festen Bezugspunkt im Bild."),
            ("Establishing", "wide?", "Klang des Ortes", f"Lass die Kamera für „{film}“ in einer ruhigen Totale stehen. Nimm nur die Geräusche vor Ort auf. Sprich dabei nicht."),
        ]:
            q = shot(pattern, role, film)
            q.title, q.guidance.task = name, task
            if role == "action":
                q.guidance.position, q.guidance.angle, q.guidance.motion = "Auf Augenhöhe", "Dein Blickwinkel", "Langsam schwenken"
                q.guidance.reason = "Die Zuschauer folgen deiner Blickrichtung zu dem Bereich, den du meinst."
            scene.quests.append(q)


def budget(items, target):
    """Allocate seconds by role and available evidence. Never stretch a cutaway to fill a gap."""
    limits = {"Ablauf": (12, 45, 130), "Kurz erklären": (10, 32, 90),
              "Beobachtung": (10, 28, 90), "Fortschritt": (10, 32, 100),
              "Rückschau": (6, 18, 50), "Offene Frage": (8, 24, 55),
              "Rückblick": (6, 18, 45)}
    main = [q for q in items if not q.overlay]
    bounds = [limits.get(q.guidance.function, (3, q.cut_seconds, q.cut_seconds * 2)) for q in main]
    recommended = sum(x[1] for x in bounds)
    desired = target or recommended
    low, high = (0, 1) if desired < recommended else (1, 2)
    base = sum(x[low] for x in bounds)
    width = sum(x[high] - x[low] for x in bounds)
    ratio = max(0, min(1, (desired-base) / max(1, width)))
    cumulative = assigned = 0
    for q, values in zip(main, bounds):
        cumulative += values[low] + ratio * (values[high] - values[low])
        q.cut_seconds = round(cumulative) - assigned
        assigned += q.cut_seconds
        q.raw_seconds = q.cut_seconds * 3
    return recommended
