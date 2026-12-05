# NEURALNEXUS

## Run the canteen portal locally

From the repository folder, create and activate a Python environment, then install the app's
dependencies:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create the local database and a staff login. The staff password is entered privately when
prompted:

```sh
flask --app run init-db
flask --app run create-staff kitchen1 --name "Canteen Staff"
flask --app run run --debug
```

Open http://127.0.0.1:5000/canteen/login and sign in with the staff username and password you
created. The database is stored locally in the ignored instance/ folder.

The scanner can use the browser camera when QR detection is supported. Otherwise, paste the
opaque token from the student's current QR into the manual entry field. The server looks up the
student name and USN from that token.

Run the automated test suite with:

```sh
pytest
```
