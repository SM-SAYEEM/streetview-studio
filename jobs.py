import threading

JOB_LOCK = threading.Lock()
CANCEL = threading.Event()


def idle_status():
    return {
        "active": False,
        "kind": "",
        "tour_name": "",
        "current": 0,
        "total": 0,
        "message": "Idle",
        "error": None,
        "result": None,
        "finished_tours": [],
        "counts": {"done": 0, "unavailable": 0, "failed": 0, "skipped": 0}
    }


job_status = idle_status()


def start_job(kind, tour_name, work):
    """Run work(job_status, CANCEL) in the background."""
    global job_status
    with JOB_LOCK:
        if job_status["active"]:
            return False
        job_status = idle_status()
        job_status.update(active=True, kind=kind, tour_name=tour_name, message="Starting...")
        CANCEL.clear()
        status = job_status

    def run():
        try:
            work(status, CANCEL)
            if CANCEL.is_set():
                with JOB_LOCK:
                    status["message"] = "Cancelled. Completed images were kept."
        except Exception as error:
            with JOB_LOCK:
                status["error"] = str(error)
                status["message"] = f"Error: {error}"
        finally:
            with JOB_LOCK:
                status["active"] = False

    threading.Thread(target=run, daemon=True).start()
    return True
