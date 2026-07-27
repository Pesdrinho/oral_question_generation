import json
import os
from datetime import datetime
from typing import Any, Dict


class StepDebugger:
    """
    Utility to save inputs and outputs of each step/task in the flow.
    Saves to debug_logs directory with timestamps.
    """
    
    def __init__(self, debug_dir: str = "debug_logs"):
        """
        Initialize the StepDebugger.
        
        Args:
            debug_dir: Directory to save debug logs. Defaults to "debug_logs".
                       The directory is created relative to the project root or absolute path.
        """
        self.debug_dir = debug_dir
        self.run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.run_dir = os.path.join(self.debug_dir, f"run_{self.run_id}")
        
        if not os.path.exists(self.run_dir):
            os.makedirs(self.run_dir)
            
    def log_step(self, step_name: str, inputs: Any, outputs: Any, metadata: Dict[str, Any] = None):
        """
        Log the inputs and outputs of a specific step.
        
        Args:
            step_name: Name of the step (e.g., 'question_crew', 'answer_crew').
            inputs: input data passed to the step.
            outputs: output data received from the step.
            metadata: additional metadata (e.g., execution time, flags).
        """
        timestamp = datetime.now().strftime("%H%M%S")
        filename = f"{timestamp}_{step_name}.json"
        filepath = os.path.join(self.run_dir, filename)
        
        data = {
            "step": step_name,
            "timestamp": datetime.now().isoformat(),
            "inputs": self._serialize(inputs),
            "outputs": self._serialize(outputs),
            "metadata": self._serialize(metadata) if metadata else {}
        }
        
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            print(f"[StepDebugger] Saved step log to {filepath}")
        except Exception as e:
            print(f"[StepDebugger] Failed to save log unique file: {e}")

    def _serialize(self, obj: Any) -> Any:
        """Helper to serialize objects to JSON-compatible format."""
        if hasattr(obj, 'model_dump'):
            return obj.model_dump()
        if hasattr(obj, 'to_dict'):
            return obj.to_dict()
        if isinstance(obj, (datetime,)):
            return obj.isoformat()
        return obj
