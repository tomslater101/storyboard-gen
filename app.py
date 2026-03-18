import streamlit as st
import pandas as pd
import os
from io import BytesIO
from pptx import Presentation
from pptx.util import Inches, Pt

st.set_page_config(page_title="Storyboard Builder", layout="wide")
st.title("🎬 Offline Storyboard Generator")
st.markdown("Upload your Template, Shot List, and Frames to instantly download a finished PowerPoint deck. You can then drag this file into Google Drive to share it!")

# --- 1. FILE UPLOADERS ---
col1, col2, col3 = st.columns(3)

with col1:
    template_file = st.file_uploader("1. Master Template (.pptx)", type=['pptx'])
with col2:
    shot_list_file = st.file_uploader("2. Shot List (CSV)", type=['csv'])
with col3:
    uploaded_images = st.file_uploader("3. Frames (PNG/JPG)", accept_multiple_files=True, type=['png', 'jpg', 'jpeg'])

# --- 2. GENERATION LOGIC ---
if st.button("Generate Deck", type="primary"):
    if not template_file or not shot_list_file or not uploaded_images:
        st.error("⚠️ Please upload a template, a CSV, and at least one image frame.")
    else:
        status_text = st.empty()
        status_text.text("⚙️ Reading files...")
        
        # Read the CSV
        df = pd.read_csv(shot_list_file)
        
        # Map the uploaded images by their filenames
        image_map = {img.name: img for img in uploaded_images}
        
        # Load the PowerPoint Template
        prs = Presentation(template_file)
        
        # Use the second layout in your Master template (usually the blank one with placeholders)
        # We assume Layout 0 is a Title Slide, and Layout 1 is your Storyboard layout.
        try:
            storyboard_layout = prs.slide_layouts[1] 
        except Exception:
            storyboard_layout = prs.slide_layouts[0] # Fallback
            
        total_shots = len(df)
        progress_bar = st.progress(0)

        # Loop through every row in your CSV
        for index, row in df.iterrows():
            status_text.text(f"📝 Building Shot {row['Shot_ID']}...")
            progress_bar.progress((index + 1) / total_shots)
            
            # Create a new slide
            slide = prs.slides.add_slide(storyboard_layout)
            
            # -- INSERT TEXT --
            # This looks for placeholders and fills them
            for shape in slide.placeholders:
                if shape.placeholder_format.type == 1: # Title/Header placeholder (For Shot ID)
                    shape.text = str(row['Shot_ID'])
                elif shape.placeholder_format.type == 2: # Body placeholder (For Action/Dialogue)
                    action = str(row['Action_Lines']) if pd.notna(row['Action_Lines']) else ""
                    dialogue = str(row['Dialogue']) if pd.notna(row['Dialogue']) else ""
                    
                    text_frame = shape.text_frame
                    text_frame.clear()
                    
                    p = text_frame.paragraphs[0]
                    p.text = action
                    
                    if dialogue:
                        p2 = text_frame.add_paragraph()
                        p2.text = f"\n{dialogue}"
                        p2.font.italic = True
            
            # -- INSERT IMAGE --
            img_filename = row['Image_File']
            if img_filename in image_map:
                # Look for the Picture Placeholder (type 18)
                for shape in slide.placeholders:
                    if shape.placeholder_format.type == 18:
                        # Save the image from memory to a temp file so pptx can read it
                        temp_img_path = f"temp_{img_filename}"
                        with open(temp_img_path, "wb") as f:
                            f.write(image_map[img_filename].getbuffer())
                        
                        shape.insert_picture(temp_img_path)
                        os.remove(temp_img_path) # clean up
                        break
            else:
                st.warning(f"Image '{img_filename}' not found in uploaded files.")

        status_text.text("✅ Deck Complete!")
        progress_bar.progress(100)

        # --- 3. DOWNLOAD BUTTON ---
        # Save the finished presentation into memory
        output = BytesIO()
        prs.save(output)
        output.seek(0)
        
        st.success("Your storyboard is ready!")
        st.download_button(
            label="⬇️ Download Finished Storyboard",
            data=output,
            file_name="Generated_Storyboard.pptx",
            mime="application/vnd.openxmlformats-officedocument.presentationml.presentation"
        )
