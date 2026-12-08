A.R.M.O.R — FIRST CCTV VIDEO DEMO
================================

What this first version does
----------------------------
* Reads saved videos, grouped as section -> train -> coach -> camera.
* Detects and tracks people with YOLO and ByteTrack.
* Compares visible faces with passenger registration photos in the A.R.M.O.R database.
* Saves an annotated MP4 and short evidence clips in ai/output/.
* Checks possible passenger matches against active tickets for the configured
  train and recording time. A second-class ticket in a configured first-class
  coach creates a TC review candidate.
* Sends a possible passenger in a Divyangjan coach to TC review unless staff
  have marked that passenger eligible. Staff must verify eligibility before a
  challan can be issued for an ineligible passenger.
* Unmatched faces also go to TC review. No challan is issued for an unknown
  identity, and CCTV appearance is never used to infer disability.
* Admins can view the camera wall and private evidence archive. TCs can view
  only individual unresolved incident clips sent to their follow-up queue.

Admin camera wall
-----------------
The supplied Vashi camera clips and seven littering samples are included in ai/demo_videos/. Sign in
with an admin account and open "Cameras" in the navbar. Choose a section,
station and local train to see its coach cameras. The supplied clips are
attached to HSD0800, the prototype Harbour Slow DOWN CSMT-to-Panvel service
that stops at Vashi. Each saved clip autoplays muted and loops continuously.
Coach 5 is listed after the general feeds. The unlabelled Camera_door1.mp4 is displayed as Ladies
Coach 3, Door 1, based on the project note. The seven littering samples also appear as looping feeds,
assigned to sample ladies coaches (first- and second-class) for the demo. The feeds are not live connections
and opening the page does not create a detection or challan.
The looping wall demonstrates private camera playback only. The current AI
script does not yet classify littering/throwing actions from these four clips.
The MP4s are included in this ZIP but ignored by Git so they are not pushed to
GitHub by accident. For deployment, place them in private server storage.

The four original feeds and seven littering samples are listed on the admin
camera wall. The seven littering feeds are assigned demo ladies coaches and
first/second-class labels; these are sample labels, not verified railway
roster data. All feeds loop in the browser.

Run the labeled littering workflow
----------------------------------
The seven clips in ai/demo_videos/littering/ are listed in
ai/cctv_littering_demo.example.json. The manifest uses the names supplied with
the clips as demo labels: "detected_throwing" examples are treated as positive
labels; "not_detected" examples always go to TC follow-up. This is a routing
demo, not a littering-action model. Do not describe these labels as detections
made by the current AI model.

The littering clips use expected accounts in the manifest: the pink-shirt clip
expects passenger1.demo@example.com, the black-shirt clip expects
passenger2.demo@example.com, and the blue-shirt clip expects
passenger3.demo@example.com. A positive clip creates a demo challan only if the face
reliably matches the expected account's current registration photo across
multiple frames. If the identity is unclear or matches a different account,
the clip goes to TC review; it is not fined automatically. Each challan has a
short evidence clip attached, which the passenger can open from the
notification or challan page.

The crowded positive sample without a configured passenger and all
uncertain/covered samples go to TC review with a short clip and an in-app
notification. These labels are provided for the college demo; this script does
not independently recognize littering actions. The separate looping Cameras
page only plays the videos and does not create challans.

To scan all 11 CCTV feeds for people and registration-photo face matches
without sending any reports or creating challans, run:

   python ai/cctv_demo.py --manifest ai/cctv_all_cameras_scan.example.json --no-report

Annotated videos are written to ai/output/. The camera wall and this scan use
the saved clips; neither is a live CCTV connection.

Start the backend and, from ~/armor with the backend virtual environment
active, run:

   python ai/cctv_demo.py --manifest ai/cctv_littering_demo.example.json

The manifest labels these as Harbour / Vashi / sample train HSD0800. The
coach is "Unknown" because it is not identified in the littering clip
filenames. The clips have no embedded recording time or GPS, so Vashi is the
configured demo station and not a live position. The TC gets an in-app alert;
no telephone-call provider is configured.

This is a recorded-video prototype. It does not connect to live cameras.

Install once (Git Bash)
----------------------
1. Start in the project folder and activate the backend virtual environment:

   cd ~/armor/backend
   source venv/Scripts/activate
   cd ..

2. Install the CCTV packages into that environment:

   pip install -r ai/requirements.txt

The first run downloads the YOLO weights and two OpenCV face models. It needs
internet access the first time. Videos and downloaded model files stay on your
computer. The script reads passenger registration photos from the local
database; it does not upload the photo database to an AI service.

Start the backend in another Git Bash window
-------------------------------------------
   cd ~/armor/backend
   source venv/Scripts/activate
   python -m uvicorn app.main:app --reload

The database must be running and backend/.env must contain the same
INTERNAL_API_KEY used by the backend. A TC account must exist for its in-app
notification to have a recipient.

Run one Vashi video
-------------------
In a new Git Bash window:

   cd ~/armor
   source backend/venv/Scripts/activate
   python ai/cctv_demo.py --video "/c/Users/Alreya Fernandes/Videos/vashi_clip.mp4" --line "Harbour" --train "VASHI-DEMO" --station "Vashi" --coach "C1" --camera "door-1"

Replace the example path, train label, coach, and camera with the details of
your clip. Keep one clip assigned to one camera position. For example, the
videos from different cameras in C1 are separate entries, even though they
belong to the same train and coach.

Run several coach cameras from a manifest
-----------------------------------------
1. Copy ai/cctv_vashi.example.json to ai/cctv_vashi.json.
2. Replace each sample video path with the matching Vashi clip path. Delete
   camera rows for which you do not have a video yet. You can change coach
   names/layouts and add other trains or sections later in the same format.
3. Run:

   python ai/cctv_demo.py --manifest ai/cctv_vashi.json

The example lists four camera positions for a standard coach and three for a
Divyangjan coach. They are editable examples; use the positions in your actual
camera plan.

Output and review
-----------------
* Annotated videos and short evidence clips: ai/output/
* Uncertain-case notifications go to TCs with access to that unresolved
  incident clip only. The camera wall and archive remain admin-only.
* Admins use "Cameras" for the looping demo feeds and "CCTV alerts" for
  private incident review.
* Use --no-report to make videos without adding review alerts to the database.
* Use --max-frames 300 to try only the first 300 frames.

The app currently has no telephone/voice-call provider configured. This first
build gives TCs an in-app alert only. Automatic phone calls need a calling
service account and phone-number setup, which this demo does not send or
configure.

Important limits
----------------
Face matching can fail on low-resolution CCTV, side views, masks, blur, and
crowding. A match is only a candidate and needs staff review. The camera roster
must correctly identify each coach type. The ticket check uses the configured
train number and recording timestamp; replace VASHI-DEMO with the real train
number. Divyangjan eligibility must be verified by staff from documents. This
prototype does not connect RTSP/live CCTV streams or make phone calls.
