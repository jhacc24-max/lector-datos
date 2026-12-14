"""lector: motor gratis para leer fotos, PDF y audio y devolver datos ordenados."""
from .motor import leer, paquete_para_ia
from .rubros import Rubro

__all__ = ["leer", "paquete_para_ia", "Rubro"]
__version__ = "0.1.0"
