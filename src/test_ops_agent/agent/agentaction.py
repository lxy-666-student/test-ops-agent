
from typing import Literal

from pydantic import BaseModel, Field


class AgentAction(BaseModel):
    thought:str = Field(...,description="llm思考结果")
    action: Literal["restart_container", "get_container_logs", "finish"]
    action_input:dict=Field(default=None,description="执行的动作需要的参数")
