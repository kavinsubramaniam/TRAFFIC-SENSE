from pydantic import BaseModel


class CitizenLoginSchema(BaseModel):
    driving_license_number: str

    class Config:
        from_attributes = True


class StaffLoginSchema(BaseModel):
    email: str
    password: str

    class Config:
        from_attributes = True


class UserJWT(BaseModel):
    user_id: str
    login_id: str
    role: str

    class Config:
        from_attributes = True
