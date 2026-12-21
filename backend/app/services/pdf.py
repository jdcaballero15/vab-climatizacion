"""Armado de los PDF: comprobantes de retiro, devolución y visita, informe mensual (E09) y
detalle de factura (E04-09).

Funciones puras: reciben los datos ya leídos y devuelven los bytes. Los de E09 nunca llevan
precios (decisión de Gonza del 2026-11-10); el detalle de factura es el único con importes
y es para administración. Con fuentes base de PDF (latin-1): alcanzan para el español.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time
from io import BytesIO
from pathlib import Path

from fpdf import FPDF
from PIL import Image

from app.core.config import Settings

# El ícono del logo de VAB, azul sobre transparente (E09-07).
LOGO = Path(__file__).resolve().parent.parent / "assets" / "logo.png"


@dataclass(frozen=True)
class CompanyHeader:
    """Quién emite el PDF (E09-07): logo, nombre y, si están cargados, CUIT y domicilio."""

    name: str = "VAB Climatización"
    tax_id: str | None = None
    address: str | None = None
    logo: Path | None = LOGO

    def details(self) -> str | None:
        """La línea debajo del nombre: "CUIT ... · domicilio", o None si no hay datos."""
        parts = [f"CUIT {self.tax_id}" if self.tax_id else None, self.address]
        text = " · ".join(part for part in parts if part)
        return text or None


_LOGO_HEIGHT = 16  # mm

# Sin datos de configuración: logo y nombre.
DEFAULT_COMPANY = CompanyHeader()


def company_header(settings: Settings) -> CompanyHeader:
    return CompanyHeader(
        name=settings.company_name.strip() or CompanyHeader.name,
        tax_id=settings.company_tax_id.strip() or None,
        address=settings.company_address.strip() or None,
    )


@dataclass(frozen=True)
class ReceiptData:
    title: str
    order_number: int
    client_name: str
    client_number: str
    site: str
    equipment: str | None
    done_at: datetime
    crew: str | None
    technicians: list[str]
    condition: str | None
    signer_name: str
    signature_png: bytes | None
    # Solo la devolución: falla, reparación, observación y materiales, sin precios.
    work_lines: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class CheckLine:
    """Un ítem del checklist como quedó en la orden: el nombre copiado, nunca la plantilla."""

    name: str
    # ok, not_ok o not_applicable (CheckResult).
    result: str
    observation: str | None


@dataclass(frozen=True)
class VisitReceiptData:
    """Comprobante de visita (E09-08): el último cierre de la orden con el trabajo hecho."""

    order_number: int
    client_name: str
    client_number: str
    site: str
    equipment: str | None
    done_at: datetime
    crew: str | None
    technicians: list[str]
    # Nombre del tipo estampado en la orden; nulo si no es de mantenimiento.
    maintenance: str | None
    checks: list[CheckLine]
    # Falla, reparaciones y materiales, sin precios, de las que no llevan checklist.
    work_lines: list[str]
    observation: str | None
    photos: list[bytes]
    signer_name: str | None
    signature_png: bytes | None
    # Sin firma: el motivo que eligió la escuadrilla.
    no_signature: str | None


@dataclass(frozen=True)
class ReportLine:
    date: str
    number: int
    equipment: str
    work_type: str
    failure: str
    repair: str


@dataclass(frozen=True)
class MonthlyReportData:
    client_name: str
    client_number: str
    period: str
    lines: list[ReportLine]
    # Fecha fija para que el mismo período dé el mismo archivo (criterio 4).
    generated_for: datetime


@dataclass(frozen=True)
class InvoiceLine:
    description: str
    # Cantidad solo en materiales; precio unitario en materiales y reparaciones.
    quantity: str
    unit_price: str
    amount: str


@dataclass(frozen=True)
class InvoiceOrder:
    number: int
    client: str
    site: str
    # Vacío si la orden no tiene equipo (E04-17).
    equipment: str
    work: str
    lines: list[InvoiceLine]
    total: str


@dataclass(frozen=True)
class InvoiceDetailData:
    number: str
    issued_on: date
    orders: list[InvoiceOrder]
    total: str


def _latin(text: str) -> str:
    return text.encode("latin-1", "replace").decode("latin-1")


class _Document(FPDF):
    def __init__(self, title: str, created: datetime, company: CompanyHeader) -> None:
        super().__init__(format="A4")
        # Las fotos del celular entran en miniatura: se achican al tamaño en que se ven.
        self.oversized_images = "DOWNSCALE"
        self.set_creation_date(created)
        self.set_title(_latin(title))
        self.set_author(_latin(company.name))
        self.set_auto_page_break(auto=True, margin=15)
        self.add_page()
        self._header(company)
        self.set_font("Helvetica", "B", 13)
        self.cell(0, 8, _latin(title), new_x="LMARGIN", new_y="NEXT")
        self.ln(2)

    def _header(self, company: CompanyHeader) -> None:
        """Logo a la izquierda; al lado, el nombre y la línea de CUIT y domicilio."""
        top = self.get_y()
        indent = self.l_margin
        if company.logo is not None and company.logo.exists():
            self.image(str(company.logo), x=self.l_margin, y=top, h=_LOGO_HEIGHT)
            indent += _LOGO_HEIGHT + 4
        self.set_xy(indent, top + 1)
        self.set_font("Helvetica", "B", 16)
        self.cell(0, 9, _latin(company.name), new_x="LMARGIN", new_y="NEXT")
        details = company.details()
        if details:
            self.set_x(indent)
            self.set_font("Helvetica", "", 9)
            self.cell(0, 5, _latin(details), new_x="LMARGIN", new_y="NEXT")
        bottom = top + _LOGO_HEIGHT if indent > self.l_margin else self.get_y()
        self.set_y(max(self.get_y(), bottom) + 3)

    def field(self, label: str, value: str) -> None:
        self.set_font("Helvetica", "B", 10)
        self.cell(45, 6, _latin(label))
        self.set_font("Helvetica", "", 10)
        self.multi_cell(0, 6, _latin(value or "-"), new_x="LMARGIN", new_y="NEXT")

    def fit(self, text: str, width: float) -> str:
        """El texto que entra en la celda; si no entra, recortado con "..."."""
        clean = _latin(text)
        if self.get_string_width(clean) <= width:
            return clean
        while clean and self.get_string_width(clean + "...") > width:
            clean = clean[:-1]
        return clean.rstrip() + "..."

    def line_count(self, text: str, width: float) -> int:
        """Cuántos renglones ocupa el texto en una celda de ese ancho."""
        lines = self.multi_cell(width, 5, text, align="L", dry_run=True, output="LINES")
        return max(1, len(lines)) if isinstance(lines, list) else 1

    def output_bytes(self) -> bytes:
        return bytes(self.output())


def build_receipt(data: ReceiptData, company: CompanyHeader = DEFAULT_COMPANY) -> bytes:
    """Comprobante de retiro o devolución con la firma del cliente (E09-01, E09-02)."""
    pdf = _Document(f"{data.title} - Orden N° {data.order_number}", data.done_at, company)
    pdf.field("Cliente", f"{data.client_name} (N° {data.client_number})")
    pdf.field("Domicilio", data.site)
    pdf.field("Equipo", data.equipment or "Sin equipo cargado")
    pdf.field("Fecha", f"{data.done_at:%d/%m/%Y %H:%M}")
    pdf.field("Escuadrilla", data.crew or "-")
    pdf.field("Técnicos", ", ".join(data.technicians) or "-")
    if data.condition:
        pdf.field("Estado del equipo", data.condition)
    if data.work_lines:
        pdf.ln(2)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 7, "Trabajo realizado", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 10)
        for line in data.work_lines:
            pdf.multi_cell(0, 6, _latin(f"- {line}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)
    pdf.field("Firmó", data.signer_name)
    if data.signature_png:
        pdf.image(BytesIO(data.signature_png), w=60)
    return pdf.output_bytes()


# Estado de cada ítem: símbolo de ZapfDingbats (4 = tilde, 8 = cruz), texto y color.
_CHECK_STATES = {
    "ok": ("4", "OK", (22, 128, 61)),
    "not_ok": ("8", "Con falla", (190, 30, 45)),
    "not_applicable": (None, "No aplica", (110, 110, 110)),
}
_CHECK_WIDTHS = (78, 30, 82)
_LINE = 5
_PHOTO_HEIGHT = 30
_SIGNATURE_HEIGHT = 22


def build_visit_receipt(data: VisitReceiptData, company: CompanyHeader = DEFAULT_COMPANY) -> bytes:
    """Comprobante de visita con el trabajo realizado (E09-08). Sale del cierre guardado en
    la orden; con 13 ítems entra en una A4."""
    pdf = _Document(f"Comprobante de visita - Orden N° {data.order_number}", data.done_at, company)
    pdf.field("Cliente", f"{data.client_name} (N° {data.client_number})")
    pdf.field("Domicilio", data.site)
    pdf.field("Equipo", data.equipment or "Sin equipo cargado")
    pdf.field("Fecha", f"{data.done_at:%d/%m/%Y %H:%M}")
    pdf.field("Escuadrilla", data.crew or "-")
    pdf.field("Técnicos", ", ".join(data.technicians) or "-")
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 7, "Trabajo realizado", new_x="LMARGIN", new_y="NEXT")
    if data.maintenance:
        pdf.field("Tipo", data.maintenance)
    if data.checks:
        _check_table(pdf, data.checks)
    pdf.set_font("Helvetica", "", 10)
    for line in data.work_lines:
        pdf.multi_cell(0, 6, _latin(f"- {line}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    pdf.field("Observación", data.observation or "-")
    if data.photos:
        _photos(pdf, data.photos)
    pdf.ln(3)
    if data.signature_png:
        pdf.field("Firmó", data.signer_name or "-")
        pdf.image(BytesIO(data.signature_png), h=_SIGNATURE_HEIGHT)
    else:
        pdf.field("Sin firma", data.no_signature or "-")
    return pdf.output_bytes()


def _check_table(pdf: _Document, checks: list[CheckLine]) -> None:
    pdf.ln(1)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_fill_color(235, 241, 248)
    for width, header in zip(_CHECK_WIDTHS, ("Ítem", "Estado", "Observación"), strict=True):
        pdf.cell(width, 6, _latin(header), border=1, fill=True)
    pdf.ln()
    for check in checks:
        pdf.set_font("Helvetica", "", 9)
        observation = _latin(check.observation or "-")
        name = _latin(check.name)
        lines = max(
            pdf.line_count(name, _CHECK_WIDTHS[0]), pdf.line_count(observation, _CHECK_WIDTHS[2])
        )
        height = lines * _LINE
        if pdf.will_page_break(height):
            pdf.add_page()
        x, y = pdf.get_x(), pdf.get_y()
        pdf.rect(x, y, _CHECK_WIDTHS[0], height)
        pdf.multi_cell(_CHECK_WIDTHS[0], _LINE, name, align="L")
        pdf.set_xy(x + _CHECK_WIDTHS[0], y)
        _check_state(pdf, check.result, height)
        pdf.set_xy(x + _CHECK_WIDTHS[0] + _CHECK_WIDTHS[1], y)
        pdf.rect(pdf.get_x(), y, _CHECK_WIDTHS[2], height)
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(_CHECK_WIDTHS[2], _LINE, observation, align="L")
        pdf.set_xy(x, y + height)
    pdf.set_text_color(0, 0, 0)
    pdf.ln(2)


def _check_state(pdf: _Document, result: str, height: float) -> None:
    symbol, label, color = _CHECK_STATES.get(result, (None, result, (0, 0, 0)))
    x, y = pdf.get_x(), pdf.get_y()
    pdf.rect(x, y, _CHECK_WIDTHS[1], height)
    pdf.set_text_color(*color)
    pdf.set_x(x + 1)
    if symbol:
        pdf.set_font("ZapfDingbats", "", 9)
        pdf.cell(4, _LINE + 1, symbol)
    else:
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(4, _LINE + 1, "-")
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(_CHECK_WIDTHS[1] - 5, _LINE + 1, _latin(label))
    pdf.set_text_color(0, 0, 0)


def _photos(pdf: _Document, photos: list[bytes]) -> None:
    """Las fotos del cierre en una fila, en miniatura y sin deformar."""
    pdf.ln(1)
    if pdf.will_page_break(_PHOTO_HEIGHT + 2):
        pdf.add_page()
    gap = 3
    box = (pdf.epw - 4 * gap) / 5
    x, y = pdf.l_margin, pdf.get_y()
    for photo in photos[:5]:
        with Image.open(BytesIO(photo)) as image:
            ratio = image.width / image.height
        width, height = min(box, _PHOTO_HEIGHT * ratio), float(_PHOTO_HEIGHT)
        if width < _PHOTO_HEIGHT * ratio:
            height = width / ratio
        pdf.image(BytesIO(photo), x=x, y=y, w=width, h=height)
        x += width + gap
    pdf.set_y(y + _PHOTO_HEIGHT)


def build_monthly_report(
    data: MonthlyReportData, company: CompanyHeader = DEFAULT_COMPANY
) -> bytes:
    """Informe mensual del cliente: cada trabajo con fecha, equipo, tipo, falla y
    reparación; sin precios (E09-04)."""
    pdf = _Document(f"Informe de trabajos - {data.period}", data.generated_for, company)
    pdf.field("Cliente", f"{data.client_name} (N° {data.client_number})")
    pdf.field("Trabajos", str(len(data.lines)))
    pdf.ln(3)
    widths = (22, 16, 38, 30, 42, 42)
    headers = ("Fecha", "Orden", "Equipo", "Tipo", "Falla", "Reparación")
    pdf.set_font("Helvetica", "B", 9)
    for width, header in zip(widths, headers, strict=True):
        pdf.cell(width, 7, _latin(header), border=1)
    pdf.ln()
    pdf.set_font("Helvetica", "", 8)
    for line in data.lines:
        values = (
            line.date,
            str(line.number),
            line.equipment,
            line.work_type,
            line.failure,
            line.repair,
        )
        for width, value in zip(widths, values, strict=True):
            pdf.cell(width, 6, pdf.fit(value or "-", width - 2), border=1)
        pdf.ln()
    return pdf.output_bytes()


def build_invoice_detail(
    data: InvoiceDetailData, company: CompanyHeader = DEFAULT_COMPANY
) -> bytes:
    """Detalle de lo facturado, orden por orden, para pasarlo al sistema de facturación o
    mandárselo al cliente. No reemplaza la factura electrónica (E04-09)."""
    pdf = _Document(
        f"Detalle de la factura {data.number}", datetime.combine(data.issued_on, time()), company
    )
    pdf.field("Fecha", f"{data.issued_on:%d/%m/%Y}")
    pdf.field("Órdenes", ", ".join(f"N° {order.number}" for order in data.orders))
    widths = (100, 22, 34, 34)
    for order in data.orders:
        pdf.ln(4)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 7, _latin(f"Orden N° {order.number}"), new_x="LMARGIN", new_y="NEXT")
        pdf.field("Cliente", order.client)
        pdf.field("Domicilio", order.site)
        pdf.field("Equipo", order.equipment)
        pdf.field("Trabajo", order.work)
        pdf.set_font("Helvetica", "B", 9)
        for width, header in zip(
            widths, ("Concepto", "Cantidad", "Precio", "Importe"), strict=True
        ):
            pdf.cell(width, 7, _latin(header), border=1, align="L" if width == 100 else "R")
        pdf.ln()
        pdf.set_font("Helvetica", "", 9)
        for line in order.lines:
            pdf.cell(widths[0], 6, pdf.fit(line.description, widths[0] - 2), border=1)
            for width, value in zip(
                widths[1:], (line.quantity, line.unit_price, line.amount), strict=True
            ):
                pdf.cell(width, 6, _latin(value), border=1, align="R")
            pdf.ln()
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(sum(widths[:3]), 7, "Total de la orden", border=1, align="R")
        pdf.cell(widths[3], 7, _latin(order.total), border=1, align="R")
        pdf.ln()
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(sum(widths[:3]), 8, "Total facturado", align="R")
    pdf.cell(widths[3], 8, _latin(data.total), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)
    pdf.set_font("Helvetica", "I", 8)
    pdf.multi_cell(0, 5, _latin("Documento no válido como factura."))
    return pdf.output_bytes()
