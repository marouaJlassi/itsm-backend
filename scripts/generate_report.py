import base64, html, json, os, shutil, subprocess, urllib.request
from datetime import datetime, timezone
from pathlib import Path

E = html.escape
env = os.getenv
OUT = Path("pipeline-report")
OUT.mkdir(exist_ok=True)
K = {"crit": 0, "high": 0, "cov": "—"}

BUILD_NUMBER = env("BUILD_NUMBER", "")
BASE = env("BUILD_URL", "#").rstrip("/") + "/"
DOCKERHUB_USER = env("DOCKERHUB_USER", "maroua256")
IMAGE_NAME = env("IMAGE_NAME", "itsm-backend")
IMAGE = env("IMAGE", f"{DOCKERHUB_USER}/{IMAGE_NAME}:{BUILD_NUMBER}")
NEXUS_URL = env("NEXUS_URL", "http://127.0.0.1:8081/repository/itsm-releases").rstrip("/")
SONAR_URL = env("SONAR_HOST_URL", "http://127.0.0.1:9000").rstrip("/")
ARCHIVE = f"itsm-backend-{BUILD_NUMBER}.tar.gz"
K8S_NS = "itsm-tickets"

# Names must match the stage names in the Jenkinsfile exactly.
STAGES = [
    ("Checkout", "📥", "Récupère le code depuis GitHub (branche main)."),
    ("Install Dependencies", "📚", "Installe les dépendances avec npm ci."),
    ("Prisma Generate", "🧬", "Génère le client Prisma."),
    ("Lint", "🧹", "Vérifie le style et la qualité du code (ESLint)."),
    ("Tests and Coverage", "🧪", "Tests unitaires Jest et couverture de code."),
    ("Build", "🔨", "Compile le projet NestJS (dist/)."),
    ("SonarQube Analysis", "🔍", "Bugs, vulnérabilités, code smells et Quality Gate."),
    ("Trivy FS Scan", "🛡️", "Vulnérabilités dans le code et les dépendances npm."),
    ("Docker Build", "🐳", "Construit l'image Docker du backend."),
    ("Trivy Docker Image Scan", "🛡️", "Vulnérabilités dans l'image Docker."),
    ("Docker Hub Push", "🚀", "Publie l'image sur Docker Hub."),
    ("Package Release", "🎁", "Crée l'archive .tar.gz de la release."),
    ("Publish to Nexus", "📦", "Publie l'archive sur Nexus."),
    ("Docker compose", "🧩", "Lance l'application avec Docker Compose."),
    ("Deploy to Kubernetes", "☸️", "Déploie sur Minikube (namespace itsm-tickets)."),
    ("Monitoring", "📈", "Vérifie Prometheus, Grafana, postgres-exporter et cAdvisor."),
]

ST = {
    "SUCCESS": ("Réussi", "ok"), "FAILED": ("Échoué", "ko"),
    "UNSTABLE": ("Instable", "warn"), "ABORTED": ("Annulé", "warn"),
    "NOT_EXECUTED": ("Non exécuté", "mute"), "IN_PROGRESS": ("En cours", "info"),
}


def get_stages():
    build_url = env("BUILD_URL", "").rstrip("/")
    user, token = env("JENKINS_USER"), env("JENKINS_TOKEN")
    if not (build_url and user and token):
        print("Variables Jenkins manquantes")
        return {}
    auth = base64.b64encode(f"{user}:{token}".encode()).decode()
    req = urllib.request.Request(build_url + "/wfapi/describe",
                                 headers={"Authorization": f"Basic {auth}"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return {s["name"]: s for s in json.load(r).get("stages", [])}
    except Exception as exc:
        print("API Jenkins indisponible:", exc)
        return {}


def dur(ms):
    m, s = divmod(int((ms or 0) / 1000), 60)
    return f"{m} min {s:02d} s" if m else f"{s} s"


def git_short():
    if env("GIT_SHORT"):
        return env("GIT_SHORT")
    if env("GIT_COMMIT"):
        return env("GIT_COMMIT")[:7]
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"],
                                       text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return ""


def btn(href, label, blank=True):
    t = " target='_blank' rel='noopener'" if blank else ""
    return f"<a class='btn'{t} href='{E(href)}'>{E(label)}</a>"


NA = "<p class='muted'>Rapport introuvable.</p>"


def trivy(path):
    def run():
        p = Path(path)
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return NA
        shutil.copy2(p, OUT / p.name)
        vulns = [v for r in (d.get("Results") or []) for v in (r.get("Vulnerabilities") or [])]
        crit = sum(1 for v in vulns if v.get("Severity") == "CRITICAL")
        high = sum(1 for v in vulns if v.get("Severity") == "HIGH")
        K["crit"] += crit
        K["high"] += high
        vulns.sort(key=lambda v: (v.get("Severity") != "CRITICAL", v.get("PkgName", "")))
        out = f"<p><b class='ko-t'>{crit}</b> critiques — <b class='warn-t'>{high}</b> élevées</p>"
        if vulns:
            rows = "".join(
                f"<tr><td>{E(v.get('Severity',''))}</td><td>{E(v.get('VulnerabilityID',''))}</td>"
                f"<td>{E(v.get('PkgName',''))}</td><td>{E(v.get('InstalledVersion',''))}</td>"
                f"<td>{E(v.get('FixedVersion') or '—')}</td></tr>" for v in vulns[:40])
            out += ("<div class='scroll'><table><thead><tr><th>Sévérité</th><th>CVE</th><th>Paquet</th>"
                    f"<th>Installée</th><th>Corrigée</th></tr></thead><tbody>{rows}</tbody></table></div>")
            if len(vulns) > 40:
                out += f"<p class='muted'>40 premières sur {len(vulns)} — voir le JSON complet.</p>"
        else:
            out += "<p class='good'>✔ Aucune vulnérabilité HIGH/CRITICAL.</p>"
        return out + f"<p><a class='btn' href='{E(p.name)}'>Télécharger le JSON</a></p>"
    return run


def coverage():
    """Parse Jest's coverage/lcov.info (also used by SonarQube)."""
    p = Path("coverage/lcov.info")
    if not p.exists():
        return NA
    s = dict.fromkeys(("LF", "LH", "BRF", "BRH", "FNF", "FNH"), 0)
    for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
        k, _, v = line.partition(":")
        if k in s:
            s[k] += int(v)
    pct = lambda h, t: f"{100 * h / t:.1f} %" if t else "—"
    K["cov"] = pct(s["LH"], s["LF"])
    rows = "".join(f"<tr><td>{n}</td><td>{s[h]} / {s[t]}</td><td>{pct(s[h], s[t])}</td></tr>"
                   for n, h, t in (("Lignes", "LH", "LF"), ("Branches", "BRH", "BRF"),
                                   ("Fonctions", "FNH", "FNF")))
    table = ("<div class='scroll'><table><thead><tr><th>Type</th><th>Couvert</th><th>Taux</th></tr>"
             f"</thead><tbody>{rows}</tbody></table></div>")
    return table + "<p>" + btn(BASE + "artifact/coverage/lcov-report/index.html",
                               "Ouvrir le rapport de couverture") + "</p>"


def sonar():
    return "<p>" + btn(f"{SONAR_URL}/dashboard?id=itsm-backend", "Ouvrir SonarQube") + "</p>"


def docker_build():
    return f"<p class='facts'>Image : <code>{E(IMAGE)}</code> et <code>:latest</code></p>"


def docker_push():
    url = f"https://hub.docker.com/r/{DOCKERHUB_USER}/{IMAGE_NAME}/tags"
    return (f"<p class='facts'>Image : <code>{E(IMAGE)}</code></p><p>"
            + btn(url, "Voir sur Docker Hub") + "</p>")


def package():
    return f"<p class='facts'>Archive : <code>{E(ARCHIVE)}</code> (dist, package*.json, prisma)</p>"


def nexus():
    return (f"<p class='facts'>Artefact : <code>{E(ARCHIVE)}</code></p><p>"
            + btn(f"{NEXUS_URL}/{ARCHIVE}", "Télécharger depuis Nexus") + "</p>")


def k8s():
    return (f"<p class='facts'>Namespace : <code>{K8S_NS}</code> — déploiements "
            "<code>postgres</code> et <code>itsm-backend</code></p>")


def monitoring():
    return ("<p>" + btn("http://localhost:9090/targets", "Prometheus") + " "
            + btn("http://localhost:3001", "Grafana") + "</p>")


DET = {
    "Tests and Coverage": coverage,
    "SonarQube Analysis": sonar,
    "Trivy FS Scan": trivy("trivy-report.json"),
    "Docker Build": docker_build,
    "Trivy Docker Image Scan": trivy("trivy-image-report.json"),
    "Docker Hub Push": docker_push,
    "Package Release": package,
    "Publish to Nexus": nexus,
    "Deploy to Kubernetes": k8s,
    "Monitoring": monitoring,
}

CSS = """
:root{--bg:#f4f6fb;--card:#fff;--text:#1d2433;--muted:#6b7488;--line:#e4e8f0;--ok:#16a34a;--ko:#dc2626;--warn:#d97706;--info:#2563eb;--mute:#8b94a7;--accent:#4f46e5}
@media(prefers-color-scheme:dark){:root{--bg:#0f1420;--card:#171e2e;--text:#e6e9f2;--muted:#9aa3b8;--line:#263049}}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,sans-serif;background:var(--bg);color:var(--text);line-height:1.55}
.wrap{max-width:1050px;margin:0 auto;padding:28px 18px 60px}
header{background:linear-gradient(135deg,#4f46e5,#0ea5e9);color:#fff;border-radius:18px;padding:28px 30px;margin-bottom:22px}
header h1{margin:0 0 6px}.meta{display:flex;flex-wrap:wrap;gap:10px 22px;margin-top:14px;font-size:.88rem}
.global{display:inline-block;margin-top:14px;padding:6px 14px;border-radius:999px;background:rgba(255,255,255,.2);font-weight:600}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px;margin-bottom:24px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 18px}
.kpi b{display:block;font-size:1.8rem}.kpi span{color:var(--muted);font-size:.85rem}
.kpi.ok b{color:var(--ok)}.kpi.ko b{color:var(--ko)}.kpi.warn b{color:var(--warn)}.kpi.info b{color:var(--info)}
.stage{background:var(--card);border:1px solid var(--line);border-left:6px solid var(--mute);border-radius:16px;padding:18px 22px;margin-bottom:14px}
.stage.ok{border-left-color:var(--ok)}.stage.ko{border-left-color:var(--ko)}.stage.warn{border-left-color:var(--warn)}.stage.info{border-left-color:var(--info)}
.head{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}.head h2{margin:0;font-size:1.1rem}
.badge{padding:4px 12px;border-radius:999px;font-size:.8rem;font-weight:700;color:#fff;background:var(--mute)}
.badge.ok{background:var(--ok)}.badge.ko{background:var(--ko)}.badge.warn{background:var(--warn)}.badge.info{background:var(--info)}
.desc,.muted{color:var(--muted)}.facts{font-size:.85rem;color:var(--muted);margin-bottom:8px}
.scroll{overflow-x:auto;border:1px solid var(--line);border-radius:10px;margin-bottom:10px}table{border-collapse:collapse;width:100%;font-size:.85rem}
th,td{padding:8px 12px;text-align:left;border-bottom:1px solid var(--line)}th{background:var(--bg);color:var(--muted)}
.btn{display:inline-block;padding:7px 14px;border-radius:9px;background:var(--accent);color:#fff;text-decoration:none;font-size:.85rem;font-weight:600;margin-right:6px}
.good{color:var(--ok);font-weight:600}.ko-t{color:var(--ko)}.warn-t{color:var(--warn)}
footer{text-align:center;color:var(--muted);font-size:.8rem;margin-top:30px}
"""

jobs = get_stages()
total = {"ok": 0, "ko": 0, "other": 0}
sections = ""
for name, icon, desc in STAGES:
    job = jobs.get(name)
    label, cls = ST.get(job.get("status"), ("Inconnu", "mute")) if job else ("Non trouvé", "mute")
    total[cls if cls in ("ok", "ko") else "other"] += 1
    facts = f"Stage : <code>{E(name)}</code>"
    if job:
        facts += f" — Durée : {dur(job.get('durationMillis'))}"
    try:
        details = DET.get(name, lambda: "")()
    except Exception as exc:
        details = f"<p class='muted'>Erreur : {E(str(exc))}</p>"
    sections += (f"<section class='stage {cls}'><div class='head'><h2>{icon} {E(name)}</h2>"
                 f"<span class='badge {cls}'>{label}</span></div><p class='desc'>{E(desc)}</p>"
                 f"<div class='facts'>{facts}</div>{details}</section>")

if total["ko"]:
    verdict = f"⚠️ {total['ko']} stage(s) en échec"
elif total["ok"] == len(STAGES):
    verdict = "✅ Tous les stages sont réussis"
else:
    verdict = "ℹ️ Certains stages sont ignorés ou introuvables"

now = datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M UTC")
job_name = env("JOB_NAME", "itsm-backend")
page = f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Rapport Jenkins — {E(job_name)}</title><style>{CSS}</style></head>
<body><div class="wrap"><header><h1>Rapport du pipeline Jenkins</h1>
<p>{E(job_name)} — qualité, sécurité et déploiements</p>
<div class="meta"><span>🔖 Commit : <b>{E(git_short())}</b></span>
<span>🔗 <a style="color:#fff" href="{E(BASE)}">Build #{E(BUILD_NUMBER)}</a></span>
<span>🐳 {E(IMAGE)}</span>
<span>🕒 {now}</span></div><div class="global">{E(verdict)}</div></header>
<div class="cards">
<div class="kpi ok"><b>{total['ok']}</b><span>Stages réussis</span></div>
<div class="kpi ko"><b>{total['ko']}</b><span>Stages échoués</span></div>
<div class="kpi warn"><b>{total['other']}</b><span>Autres</span></div>
<div class="kpi info"><b>{E(K['cov'])}</b><span>Couverture (lignes)</span></div>
<div class="kpi ko"><b>{K['crit']}</b><span>Vulnérabilités critiques</span></div>
<div class="kpi warn"><b>{K['high']}</b><span>Vulnérabilités élevées</span></div>
</div>{sections}<footer>Généré par Jenkins — {now}</footer></div></body></html>"""

(OUT / "index.html").write_text(page, encoding="utf-8")
print("Rapport généré : pipeline-report/index.html")
