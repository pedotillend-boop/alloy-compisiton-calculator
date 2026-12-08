"""Charge calculator for alloy melting and casting. Run: python app.py"""
from flask import Flask, render_template_string, request

app = Flask(__name__)

# Typical grades (wt%). Anything not listed is suggested as a pure element.
LIBRARY = {
    "Al": {"Cu": ("Al-50Cu", 50), "Si": ("Al-20Si", 20), "Mn": ("Al-10Mn", 10),
           "Fe": ("Al-10Fe", 10), "Ti": ("Al-10Ti", 10), "B": ("Al-3B", 3),
           "Cr": ("Al-10Cr", 10), "Zr": ("Al-10Zr", 10), "Ni": ("Al-20Ni", 20),
           "Sr": ("Al-10Sr", 10)},
    "Cu": {"P": ("Cu-15P", 15), "Si": ("Cu-10Si", 10), "Cr": ("Cu-10Cr", 10),
           "Zr": ("Cu-33Zr", 33), "Mn": ("Cu-30Mn", 30)},
    "Mg": {"Zr": ("Mg-30Zr", 30), "Y": ("Mg-30Y", 30), "Gd": ("Mg-30Gd", 30),
           "Mn": ("Mg-5Mn", 5)},
}


def number(text, label, low, high):
    try:
        value = float(text)
    except ValueError:
        raise ValueError(f"{label}: enter a number.")
    if not low <= value <= high:
        raise ValueError(f"{label}: must be between {low} and {high}.")
    return value


def read_targets(form, base):
    targets = {}
    for el, pct, rec in zip(form.getlist("el"), form.getlist("pct"), form.getlist("rec")):
        el = el.strip().capitalize()
        if not el:
            continue
        if el == base or el in targets:
            raise ValueError(f"{el}: list each alloying element once, without the base metal.")
        targets[el] = (number(pct, f"{el} wt%", 0.0001, 99),
                       number(rec or "100", f"{el} recovery", 1, 100) / 100)
    if not targets:
        raise ValueError("Add at least one alloying element.")
    if sum(t for t, _ in targets.values()) >= 100:
        raise ValueError("Alloying elements must total less than 100%.")
    return targets


def suggest(base, targets):
    rows = []
    for el in targets:
        name, pct = LIBRARY.get(base, {}).get(el, (f"Pure {el}", 100))
        rows.append((name, f"{el}={pct}"))
    return rows


def read_masters(rows):
    masters = []
    for name, text in rows:
        if not text.strip():
            continue
        comp = {}
        for part in text.split(","):
            el, _, pct = part.partition("=")
            comp[el.strip().capitalize()] = number(pct, f"{name or text}", 0.001, 100) / 100
        if sum(comp.values()) > 1.000001:
            raise ValueError(f"{name or text}: composition is over 100%.")
        masters.append((name.strip() or text, comp))
    return masters


def calculate(base, purity, targets, masters):
    """Non-negative least squares on element balances, for a 1000 g melt."""
    for el in targets:
        if not any(el in comp for _, comp in masters):
            raise ValueError(f"No master alloy supplies {el}.")
    # Each equation is divided by its target so trace elements count equally.
    A = [[comp.get(el, 0) * rec / (pct * 10) for _, comp in masters]
         for el, (pct, rec) in targets.items()]
    x = [0.0] * len(masters)
    residual = [-1.0] * len(targets)
    for _ in range(20000):
        for j in range(len(masters)):
            norm = sum(row[j] ** 2 for row in A)
            if norm:
                new = max(0, x[j] - sum(r * row[j] for r, row in zip(residual, A)) / norm)
                residual = [r + row[j] * (new - x[j]) for r, row in zip(residual, A)]
                x[j] = new
    base_g = 1000 - sum(x)
    if base_g < 0:
        raise ValueError("Not achievable: these master alloys are too dilute. Use richer ones.")

    found = {}
    for (_, comp), grams in zip(masters, x):
        for el, frac in comp.items():
            rec = targets[el][1] if el in targets else 1
            found[el] = found.get(el, 0) + grams * frac * rec
        found[base] = found.get(base, 0) + grams * (1 - sum(comp.values()))
    found[base] = found.get(base, 0) + base_g * purity
    found["Impurities from base"] = base_g * (1 - purity)
    total = sum(found.values())

    weights = [(f"{base} base metal", base_g)] + [(n, g) for (n, _), g in zip(masters, x)]
    final = [(el, g / total * 100, targets.get(el, (None,))[0]) for el, g in found.items()]
    off = [el for el, pct, t in final if t and abs(pct - t) > 0.02 * t]
    return weights, final, off


PAGE = """
<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Melt charge calculator</title>
<style>
 :root{color-scheme:light dark}
 body{font-family:system-ui,sans-serif;max-width:40rem;margin:2rem auto;padding:0 1rem}
 input,button{font:inherit;padding:.4rem;margin:.15rem 0;max-width:100%}
 .row input{width:30%} td,th{padding:.3rem .8rem;text-align:left}
 .warn{border-left:4px solid #d33;padding-left:.8rem}
</style></head><body>
<h1>Melt charge calculator</h1>
<form method="post">
 <h2>1. Base metal</h2>
 <label>Symbol <input name="base" value="{{ f.get('base','Al') }}" size="4" required></label>
 <label>Purity % <input name="purity" value="{{ f.get('purity','99.99') }}" size="8" required></label>
 <h2>2. Required composition</h2>
 <p>Element, wt%, and recovery % (lower it for losses such as Mg burn-off).</p>
 <div id="targets">{% for el,pct,rec in targets %}
  <div class="row"><input name="el" value="{{el}}" placeholder="Cu" aria-label="Element">
  <input name="pct" value="{{pct}}" placeholder="4.5" aria-label="wt%">
  <input name="rec" value="{{rec}}" placeholder="100" aria-label="Recovery %"></div>{% endfor %}</div>
 <button type="button" onclick="add('targets')">Add element</button>
 <h2>3. Master alloys</h2>
 <p>Name and composition, e.g. <b>Cu=50</b> or <b>Ti=5, B=1</b>. The balance is taken as base metal.</p>
 <div id="masters">{% for name,comp in masters %}
  <div class="row"><input name="mname" value="{{name}}" placeholder="Al-50Cu" aria-label="Name">
  <input name="mcomp" value="{{comp}}" placeholder="Cu=50" aria-label="Composition"></div>{% endfor %}</div>
 <button type="button" onclick="add('masters')">Add master alloy</button>
 <button name="action" value="suggest">Suggest master alloys</button>
 <h2>4. Casting weight</h2>
 <label>Grams <input name="weight" value="{{ f.get('weight','1000') }}"></label>
 <p><button name="action" value="calc">Calculate charge</button></p>
</form>
{% if error %}<p class="warn" role="alert">{{ error }}</p>{% endif %}
{% if result %}
 <h2>Charge weights</h2>
 <table><tr><th>Material</th><th>1000 g melt</th>{% if weight != 1000 %}<th>{{weight}} g melt</th>{% endif %}</tr>
 {% for name,g in result[0] %}<tr><td>{{name}}</td><td>{{'%.2f'|format(g)}} g</td>
 {% if weight != 1000 %}<td>{{'%.2f'|format(g*weight/1000)}} g</td>{% endif %}</tr>{% endfor %}</table>
 <h2>Expected composition</h2>
 <table><tr><th>Element</th><th>Expected wt%</th><th>Required</th></tr>
 {% for el,pct,t in result[1] %}<tr><td>{{el}}</td><td>{{'%.3f'|format(pct)}}</td><td>{{t if t else ''}}</td></tr>{% endfor %}</table>
 {% if result[2] %}<p class="warn">Off target by more than 2%: {{ result[2]|join(', ') }}. Change the master alloys.</p>{% endif %}
{% endif %}
<script>
function add(id){const box=document.getElementById(id),row=box.lastElementChild.cloneNode(true);
 row.querySelectorAll('input').forEach(i=>i.value='');box.appendChild(row)}
</script></body></html>
"""


@app.route("/", methods=["GET", "POST"])
def home():
    f = request.form
    targets = list(zip(f.getlist("el"), f.getlist("pct"), f.getlist("rec"))) or [("", "", "")]
    masters = list(zip(f.getlist("mname"), f.getlist("mcomp"))) or [("", "")]
    result = error = None
    weight = 1000
    if request.method == "POST":
        try:
            base = f["base"].strip().capitalize()
            wanted = read_targets(f, base)
            if f.get("action") == "suggest":
                masters = suggest(base, wanted)
            else:
                purity = number(f["purity"], "Purity", 50, 100) / 100
                weight = number(f["weight"], "Casting weight", 1, 1e9)
                result = calculate(base, purity, wanted, read_masters(masters))
        except ValueError as e:
            error = str(e)
    return render_template_string(PAGE, f=f, targets=targets, masters=masters,
                                  result=result, error=error, weight=weight)


if __name__ == "__main__":
    app.run()
