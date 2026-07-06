from sqlalchemy import Table, Column, Integer, String, Boolean, ForeignKey
from sqlalchemy.orm import relationship
from app.database import Base

user_servicios = Table(
    "user_servicios",
    Base.metadata,
    Column("id_user", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("id_servicio", Integer, ForeignKey("servicios.id", ondelete="CASCADE"), primary_key=True)
)

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(50), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    email = Column(String(100), nullable=True)
    active = Column(Boolean, default=True, nullable=False)

    # Relación muchos-a-muchos con Roles a través de UserRole
    roles = relationship("Role", secondary="user_roles", back_populates="users")
    
    # Relación muchos-a-muchos con especialidades permitidas
    servicios = relationship("Service", secondary=user_servicios)

    def has_permission(self, permission_name: str) -> bool:
        # En una arquitectura modular, los roles tienen permisos específicos
        # Para simplificar, si el rol de un usuario contiene permisos con este nombre, retornamos True
        # Admins tienen todos los permisos.
        for role in self.roles:
            if role.name == "ADMIN":
                return True
            # En nuestro diseño, vinculamos permisos como strings en una estructura flexible
            if permission_name in getattr(role, 'permissions', '').split(','):
                return True
        return False

class Role(Base):
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(50), unique=True, nullable=False, index=True)
    description = Column(String(255), nullable=True)
    permissions = Column(String(1000), default="", nullable=False) # Lista separada por comas de permisos

    users = relationship("User", secondary="user_roles", back_populates="roles")

class UserRole(Base):
    __tablename__ = "user_roles"

    id_user = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    id_role = Column(Integer, ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True)
