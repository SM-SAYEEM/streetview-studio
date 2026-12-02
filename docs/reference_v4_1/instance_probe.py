"""Card W1. Find an already running StreetView Studio so a second launch just opens it."""
import http.client
import json

APP_ID = "streetview-studio"


def ping_payload(version):
    return {"app": APP_ID, "version": version}


def find_running_instance(ports, host="127.0.0.1", timeout=0.4):
    """Return the port of a running Studio instance, else None. Never raises."""
    for port in ports:
        conn = None
        try:
            conn = http.client.HTTPConnection(host, port, timeout=timeout)
            conn.request("GET", "/api/ping", headers={"Host": f"localhost:{port}"})
            response = conn.getresponse()
            if response.status == 200 and json.loads(response.read(4096)).get("app") == APP_ID:
                return port
        except (OSError, ValueError, http.client.HTTPException):
            pass
        finally:
            if conn is not None:
                conn.close()
    return None
