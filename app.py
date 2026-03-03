import streamlit as st
import pandas as pd
import os
import shutil
from google.oauth2 import service_account
from googleapiclient.discovery import build
from google.cloud import storage

# --- APP CONFIGURATION ---
st.set_page_config(page_title="Storyboard Builder", layout="wide")
st.title("🎬 AI Pre-Production: Storyboard Generator")
st.markdown("Upload your Shot List and Frames to generate a Google Slides deck automatically.")

# --- SIDEBAR CONFIG ---
with st.sidebar:
    st.header("Configuration")
    service_account_file = st.file_uploader("Upload credentials.json", type=['json'])
    
    # Text Inputs for IDs (Pre-filled with placeholders)
    template_id = st.text_input("Master Template ID", value="YOUR_TEMPLATE_ID_HERE")
    layout_id = st.text_input("Layout ID (from Template)", value="YOUR_LAYOUT_ID_HERE")
    bucket_name = st.text_input("GCS Bucket Name", value="sapporo-storyboard-assets")

# --- HELPER FUNCTIONS ---
def get_services(creds_file):
    """Authenticates with Google APIs using the uploaded JSON."""
    # Write the uploaded JSON to a temp file for the libraries to use
    with open("temp_creds.json", "wb") as f:
        f.write(creds_file.getbuffer())
    
    creds = service_account.Credentials.from_service_account_file(
        "temp_creds.json",
        scopes=['https://www.googleapis.com/auth/presentations', 
                'https://www.googleapis.com/auth/drive',
                'https://www.googleapis.com/auth/devstorage.read_write']
    )
    slides_service = build('slides', 'v1', credentials=creds)
    drive_service = build('drive', 'v3', credentials=creds)
    storage_client = storage.Client(credentials=creds, project=creds.project_id)
    
    return slides_service, drive_service, storage_client

def upload_image_to_gcs(storage_client, file_obj, filename, bucket_name):
    """Uploads a file object directly to GCS and returns public link."""
    try:
        bucket = storage_client.bucket(bucket_name)
        blob = bucket.blob(filename)
        # Reset pointer to start of file
        file_obj.seek(0)
        blob.upload_from_file(file_obj)
        blob.make_public() # Ensure bucket permissions allow this
        return blob.public_url
    except Exception as e:
        st.error(f"Upload failed for {filename}: {e}")
        return None

# --- MAIN APP LOGIC ---

# 1. File Uploaders
col1, col2 = st.columns(2)
with col1:
    shot_list_file = st.file_uploader("1. Upload Shot List (CSV)", type=['csv'])

with col2:
    uploaded_images = st.file_uploader("2. Upload Frames (PNG/JPG)", accept_multiple_files=True, type=['png', 'jpg', 'jpeg'])

# 2. Preview Data
if shot_list_file is not None:
    df = pd.read_csv(shot_list_file)
    st.subheader("Shot List Preview")
    st.dataframe(df.head(), use_container_width=True)

# 3. Generation Button
if st.button("Generate Deck", type="primary"):
    if not service_account_file or not shot_list_file or not uploaded_images:
        st.error("Please upload credentials, a shot list, and images first.")
    else:
        # Initialize Services
        slides_service, drive_service, storage_client = get_services(service_account_file)
        
        progress_bar = st.progress(0)
        status_text = st.empty()
        
        # A. Create Deck Copy
        status_text.text("Creating new presentation from template...")
        copy_body = {'name': 'Generated Storyboard Deck'}
        drive_response = drive_service.files().copy(
            fileId=template_id, body=copy_body).execute()
        new_deck_id = drive_response.get('id')
        
        # B. Map Uploaded Images for Easy Access
        # Create a dictionary: {'filename.png': file_object}
        image_map = {img.name: img for img in uploaded_images}
        
        requests = []
        total_shots = len(df)
        
        # C. Build Slides
        for index, row in df.iterrows():
            # Update Progress
            progress = (index + 1) / total_shots
            progress_bar.progress(progress)
            status_text.text(f"Processing Shot {row['Shot_ID']}...")
            
            new_slide_id = f"slide_{index}_gen"
            
            # 1. Create Slide
            requests.append({
                'createSlide': {
                    'objectId': new_slide_id,
                    'slideLayoutReference': {'layoutId': layout_id},
                    'placeholderIdMappings': [
                        {'layoutPlaceholder': {'type': 'TITLE'}, 'objectId': f"title_{index}"},
                        {'layoutPlaceholder': {'type': 'BODY'}, 'objectId': f"body_{index}"},
                        {'layoutPlaceholder': {'type': 'PICTURE'}, 'objectId': f"pic_{index}"}
                    ]
                }
            })
            
            # 2. Text Content
            requests.append({'insertText': {'objectId': f"title_{index}", 'text': str(row['Shot_ID'])}})
            full_text = f"{row['Action_Lines']}\n\n{str(row['Dialogue']) if pd.notna(row['Dialogue']) else ''}"
            requests.append({'insertText': {'objectId': f"body_{index}", 'text': full_text}})
            
            # 3. Image Handling
            img_filename = row['Image_File']
            if img_filename in image_map:
                # Upload to GCS on the fly
                public_url = upload_image_to_gcs(
                    storage_client, 
                    image_map[img_filename], 
                    img_filename, 
                    bucket_name
                )
                
                if public_url:
                    requests.append({
                        'replaceImage': {
                            'imageObjectId': f"pic_{index}",
                            'imageReplaceMethod': 'CENTER_CROP',
                            'url': public_url
                        }
                    })
            else:
                st.warning(f"Warning: Image '{img_filename}' in CSV not found in uploaded files.")

        # D. Execute Batch Update
        status_text.text("Finalizing deck...")
        if requests:
            slides_service.presentations().batchUpdate(
                presentationId=new_deck_id, body={'requests': requests}).execute()
        
        progress_bar.progress(100)
        status_text.text("Complete!")
        
        # Success Message with Link
        url = f"https://docs.google.com/presentation/d/{new_deck_id}"
        st.success(f"Deck Generated Successfully! [Click to Open]({url})")
        st.balloons()
