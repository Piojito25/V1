#!/usr/bin/env python3
"""Sincroniza Mercado Pago y genera los datos del dashboard "Mis Finanzas".

Uso:  python3 agente/sync_mp.py [--desde 2026-10-05]

- La clave de Mercado Pago la agrega el proxy del entorno (no va en el código).
- Lee agente/config.json (reglas y gastos fijos) y agente/estado.json
  (respuestas del usuario: clasificación de transferencias, ingresos, tarjeta).
- Escribe en agente/salida/: movimientos.json, fijos.json, ingresos.json,
  resumen.json y pendientes.json.

Criterio: base caja. Cuenta como gasto la plata que SALE de tu saldo.
Las compras con tarjeta de crédito o con Mercado Crédito se muestran como
"financiado" y no suman: se cuentan cuando pagás el resumen o la cuota.
"""
import argparse
import datetime as dt
import json
import pathlib
import re
import urllib.request

BASE = pathlib.Path(__file__).resolve().parent
API = "https://api.mercadopago.com"
TZ = dt.timezone(dt.timedelta(hours=-3))


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "mis-finanzas"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def cargar(nombre, defecto):
    p = BASE / nombre
    return json.loads(p.read_text()) if p.exists() else defecto


def bajar_pagos(user_id, desde):
    pagos = {}
    for rol in ("payer", "collector"):
        off = 0
        while True:
            d = get(f"{API}/v1/payments/search?sort=date_created&criteria=desc&limit=100&offset={off}"
                    f"&range=date_created&begin_date={desde}T00:00:00.000-03:00&end_date=NOW&{rol}.id={user_id}")
            res = d.get("results", [])
            for p in res:
                p.setdefault("_roles", set()).add(rol)
                if p["id"] in pagos:
                    pagos[p["id"]]["_roles"].add(rol)
                else:
                    pagos[p["id"]] = p
            off += len(res)
            if not res or off >= d.get("paging", {}).get("total", 0):
                break
    return list(pagos.values())


_apodos = {}


def apodo(uid):
    if uid is None:
        return ""
    if uid not in _apodos:
        try:
            _apodos[uid] = get(f"{API}/users/{uid}").get("nickname") or str(uid)
        except Exception:
            _apodos[uid] = str(uid)
    return _apodos[uid]


def categoria(desc, poi, reglas):
    for cat, palabras in reglas.items():
        if any(re.search(p, desc, re.I) for p in palabras):
            return cat
    if poi == "CHECKOUT" and desc:
        return "Compras Mercado Libre"
    return "Otros"


def clasificar(p, cfg, estado):
    desc = (p.get("description") or "").strip()
    op = p.get("operation_type")
    roles = p["_roles"]
    poi = (p.get("point_of_interaction") or {}).get("type")
    medio = p.get("payment_type_id")
    coll = (p.get("collector") or {}).get("id")
    desc = re.sub(r"^Producto de ", "", desc)
    fila = {
        "id": str(p["id"]),
        "fecha": p["date_created"][:10],
        "mes": p["date_created"][:7],
        "descripcion": desc or op,
        "monto": float(p.get("transaction_amount") or 0),
        "medio": {"account_money": "Saldo MP", "credit_card": "Tarjeta de crédito",
                  "digital_currency": "Mercado Crédito", "prepaid_card": "Prepaga",
                  "debit_card": "Débito"}.get(medio, medio or ""),
        "categoria": "",
        "tipo": "gasto",
    }
    override = estado.get("clasificados", {}).get(fila["id"])

    if "payer" in roles and "collector" in roles:
        fila.update(tipo="ignorado", categoria="Entre mis cuentas")
    elif "collector" in roles:
        if op == "pos_payment":
            fila.update(tipo="ignorado", categoria="Point de Rocío", descripcion="Cobro Point (Rocío)")
        elif op == "account_fund":
            fila.update(tipo="ignorado", categoria="Banco → MP")
        else:
            fila.update(tipo="entrada", categoria="Plata recibida")
    elif op == "account_fund":
        fila.update(tipo="ignorado", categoria="Banco → MP")
    elif op == "money_transfer" and poi == "PSP_TRANSFER":
        quien = apodo(coll)
        fila["descripcion"] = f"Transferencia a {quien}"
        if str(coll) in cfg["cuentas_rocio_o_propias"]:
            fila.update(tipo="a_clasificar", categoria="¿Para qué fue?")
        else:
            fila["categoria"] = cfg.get("transferencias_categoria", {}).get(quien, "Transferencias")
        if medio == "digital_currency":
            fila.update(tipo="financiado", categoria=cfg.get("transferencias_categoria", {}).get(quien, "Transferencias"))
    else:
        fila["categoria"] = categoria(desc, poi, cfg["reglas_categoria"])
        if medio == "credit_card":
            fila["tipo"] = "financiado"
        elif medio == "digital_currency":
            fila["tipo"] = "financiado"

    if override:
        fila.update(categoria=override, tipo="ignorado" if override == "No contar" else "gasto")
    return fila


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", default=None)
    args = ap.parse_args()

    cfg = cargar("config.json", {})
    estado = cargar("estado.json", {})
    hoy = dt.datetime.now(TZ).date()
    desde = args.desde or cfg.get("desde")

    me = get(f"{API}/users/me")["id"]
    pagos = [p for p in bajar_pagos(me, desde) if p.get("status") == "approved"]
    for p in pagos:
        p["_roles"] = set(p["_roles"])
    filas = sorted((clasificar(p, cfg, estado) for p in pagos), key=lambda f: f["fecha"], reverse=True)

    # Gastos cargados a mano por el usuario (efectivo, resumen de tarjeta, alquiler, etc.)
    for m in estado.get("gastos_manuales", []):
        filas.append({"id": m["id"], "fecha": m["fecha"], "mes": m["fecha"][:7], "descripcion": m["descripcion"],
                      "monto": float(m["monto"]), "medio": m.get("medio", "Manual"),
                      "categoria": m["categoria"], "tipo": "gasto"})
    filas.sort(key=lambda f: f["fecha"], reverse=True)

    try:
        dolar = get("https://dolarapi.com/v1/dolares/tarjeta")
        tarjeta = float(dolar["venta"])
        estado["dolar_tarjeta"] = {"venta": tarjeta, "fecha": dolar.get("fechaActualizacion")}
    except Exception:
        tarjeta = float(estado.get("dolar_tarjeta", {}).get("venta", 0))

    fijos = []
    for f in cfg["gastos_fijos"]:
        ars = f["monto"] * tarjeta if f["moneda"] == "USD" else f["monto"]
        fijos.append({"nombre": f["nombre"], "moneda": f["moneda"], "monto_original": f["monto"],
                      "monto_ars": round(ars), "como_se_paga": f["como_se_paga"], "vence": f.get("vence", ""),
                      "estimado": "sí" if f.get("estimado") else "no"})

    ingresos = [{"mes": k, "monto": float(v)} for k, v in sorted(estado.get("ingresos", {}).items())]

    # Promedio mensual de gastos variables (base caja), sobre los días cubiertos.
    d0 = dt.date.fromisoformat(desde)
    dias = max((hoy - d0).days + 1, 1)
    variables = sum(f["monto"] for f in filas if f["tipo"] == "gasto"
                    and f["categoria"] not in cfg["categorias_que_son_fijos"])
    prom_var = variables / dias * 30
    total_fijos = sum(f["monto_ars"] for f in fijos)
    ing_prom = (sum(i["monto"] for i in ingresos[-3:]) / len(ingresos[-3:])) if ingresos else None

    resumen = [{
        "actualizado": dt.datetime.now(TZ).isoformat(timespec="minutes"),
        "dolar_tarjeta": tarjeta,
        "fijos_mes": round(total_fijos),
        "variables_promedio_mes": round(prom_var),
        "necesitas_mes_siguiente": round(total_fijos + prom_var),
        "ingreso_promedio": round(ing_prom) if ing_prom else None,
        "diferencia": round(ing_prom - total_fijos - prom_var) if ing_prom else None,
        "dias_analizados": dias,
    }]

    pend = [{"id": f["id"], "fecha": f["fecha"], "descripcion": f["descripcion"], "monto": f["monto"]}
            for f in filas if f["tipo"] == "a_clasificar"]

    out = BASE / "salida"
    out.mkdir(exist_ok=True)
    for nombre, data in [("movimientos", filas), ("fijos", fijos), ("ingresos", ingresos),
                         ("resumen", resumen), ("pendientes", pend)]:
        (out / f"{nombre}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1))
    (BASE / "estado.json").write_text(json.dumps(estado, ensure_ascii=False, indent=1))
    print(json.dumps(resumen[0], ensure_ascii=False))


if __name__ == "__main__":
    main()
