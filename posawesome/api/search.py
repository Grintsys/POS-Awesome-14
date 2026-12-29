# apps/posawesome/posawesome/api/search.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import frappe
from frappe import _
from frappe.utils import cint


def _resolve_pos_profile_name(pos_profile):
    if not pos_profile:
        return None
    if isinstance(pos_profile, dict):
        return pos_profile.get("name")
    if isinstance(pos_profile, str):
        raw = pos_profile.strip()
        if raw.startswith("{"):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return parsed.get("name")
            except Exception:
                pass
        return raw
    return None


def _get_pos_profile_item_group_cond(pos_profile):
    profile_name = _resolve_pos_profile_name(pos_profile)
    if not profile_name:
        return ""
    frappe.has_permission("POS Profile", "read", profile_name, throw=True)
    from posawesome.posawesome.api.posapp import get_item_group_condition

    return get_item_group_condition(profile_name).replace("%", "%%")


def _item_matches_profile(item_code: str, item_group_cond: str) -> bool:
    if not item_group_cond:
        return True
    row = frappe.db.sql(
        """
        SELECT name
        FROM `tabItem`
        WHERE name = %(item_code)s
          AND disabled = 0
          AND is_sales_item = 1
          {item_group_cond}
        LIMIT 1
        """.format(item_group_cond=item_group_cond),
        {"item_code": item_code},
    )
    return bool(row)


@frappe.whitelist()
def quick_lookup(term: str, pos_profile=None):
    """
    Lookup exacto:
      1) Si term coincide EXACTO con un barcode → devuelve item_code (parent del barcode)
      2) Si term coincide EXACTO con Item.name o Item.item_code → devuelve item_code
    """
    term = (term or "").strip()
    if not term:
        return {}

    item_group_cond = _get_pos_profile_item_group_cond(pos_profile)

    # 1) Barcode exacto
    item_from_barcode = frappe.db.get_value("Item Barcode", {"barcode": term}, "parent")
    if item_from_barcode:
        if _item_matches_profile(item_from_barcode, item_group_cond):
            return {"item_code": item_from_barcode, "via": "barcode"}
        return {}

    # 2) Item exacto (name o item_code)
    item_exact = (
        frappe.db.get_value("Item", {"name": term}, "name")
        or frappe.db.get_value("Item", {"item_code": term}, "name")
    )
    if item_exact:
        if _item_matches_profile(item_exact, item_group_cond):
            return {"item_code": item_exact, "via": "item_code"}
        return {}

    return {}


@frappe.whitelist()
def items_prefix(term: str, limit: int = 20, pos_profile=None):
    """
    Búsqueda por PREFIJO (empieza con) sobre:
      - Item Barcode.barcode
      - Item.item_code
      - Item.item_name
      - Item.description

    Reglas:
      - Requiere al menos 3 caracteres
      - Devuelve hasta `limit` filas
      - Filtra items deshabilitados y no de venta
      - Ordena priorizando barcode-prefix > item_code-prefix > (name|desc)-prefix
    """
    term = (term or "").strip()
    if not term or len(term) < 3:
        return []

    like = f"{term}%"
    lim = cint(limit) or 20
    item_group_cond = _get_pos_profile_item_group_cond(pos_profile)

    # NOTA: usamos SQL directo para poder rankear con CASE + EXISTS de forma portable y eficiente.
    # Los collations usuales de MariaDB/MySQL ya son case-insensitive para LIKE.
    # Sensibilidad a tildes depende del collation de la DB (si necesitas acento-insensitive total,
    # lo abordamos en una Fase 2 con columnas normalizadas e índices).
    sql = """
        SELECT
            i.name,
            i.item_code,
            i.item_name,
            i.description,
            -- ranking de prioridad:
            (CASE
               WHEN EXISTS (
                 SELECT 1 FROM `tabItem Barcode` b
                 WHERE b.parent = i.name AND b.barcode LIKE %(like)s
               ) THEN 1
               WHEN i.item_code LIKE %(like)s THEN 2
               WHEN i.item_name LIKE %(like)s OR i.description LIKE %(like)s THEN 3
               ELSE 9
             END) AS _rank
        FROM `tabItem` i
        WHERE i.disabled = 0
          AND i.is_sales_item = 1
          {item_group_cond}
          AND (
              i.item_code LIKE %(like)s
              OR i.item_name LIKE %(like)s
              OR i.description LIKE %(like)s
              OR EXISTS (
                  SELECT 1 FROM `tabItem Barcode` b
                  WHERE b.parent = i.name AND b.barcode LIKE %(like)s
              )
          )
        ORDER BY _rank ASC, i.item_code ASC
        LIMIT %(limit)s
    """.format(item_group_cond=item_group_cond)

    rows = frappe.db.sql(sql, {"like": like, "limit": lim}, as_dict=True)
    # No devolvemos el campo interno de rank
    for r in rows:
        r.pop("_rank", None)
    return rows


@frappe.whitelist()
def items_contains(term: str, limit: int = 20, pos_profile=None):
    """
    Búsqueda CLÁSICA (contains) como fallback o cuando el usuario incluye '%':
      - Busca '%term%' en item_code, item_name, description y barcodes relacionados
      - Devuelve hasta `limit` filas
      - Filtra items deshabilitados y no de venta
      - Orden: item_code asc (puedes ajustar)
    """
    term = (term or "").strip()
    if not term:
        return []

    like = f"%{term}%"
    lim = cint(limit) or 20
    item_group_cond = _get_pos_profile_item_group_cond(pos_profile)

    sql = """
        SELECT
            i.name,
            i.item_code,
            i.item_name,
            i.description
        FROM `tabItem` i
        WHERE i.disabled = 0
          AND i.is_sales_item = 1
          {item_group_cond}
          AND (
              i.item_code LIKE %(like)s
              OR i.item_name LIKE %(like)s
              OR i.description LIKE %(like)s
              OR EXISTS (
                  SELECT 1 FROM `tabItem Barcode` b
                  WHERE b.parent = i.name AND b.barcode LIKE %(like)s
              )
          )
        ORDER BY i.item_code ASC
        LIMIT %(limit)s
    """.format(item_group_cond=item_group_cond)

    return frappe.db.sql(sql, {"like": like, "limit": lim}, as_dict=True)
