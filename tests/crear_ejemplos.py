import sys
from fpdf import FPDF
out=sys.argv[1]
pdf=FPDF(); pdf.add_page(); pdf.set_font("Helvetica", size=11)
L=["ALBRISA S.A.C.","Cotizacion N: 612","Cliente: Constructora Ejemplo SAC","RUC: 20612345679","Fecha: 12/12/2026","",
"1.01  UND  Tubo PVC SAP 1 1/4\" x 5m   10   S/ 25.50   S/ 255.00",
"1.02  UND  Codo PVC 11/4\" x 90   8   S/ 3.20   S/ 25.60",
"1.03  ML  Cable 12 AWG   50   S/ 2.10   S/ 105.00","",
"Subtotal: S/ 385.60","IGV (18%): S/ 69.41","Total: S/ 455.01"]
for l in L: pdf.cell(0,7,l,new_x="LMARGIN",new_y="NEXT")
pdf.output(out)
