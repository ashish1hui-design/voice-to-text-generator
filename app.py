
import streamlit as st
import speech_recognition as sr
import tempfile
import os
import sounddevice as sd
import soundfile as sf
import numpy as np
import google.generativeai as genai
from datetime import datetime
import io
from fpdf import FPDF
import time
import textwrap

# Page config
st.set_page_config(
    page_title="Lecture Voice-to-Notes Generator",
    page_icon="🎓",
    layout="wide"
)

# Initialize session state
if 'transcribed_text' not in st.session_state:
    st.session_state.transcribed_text = ""
if 'generated_content' not in st.session_state:
    st.session_state.generated_content = ""
if 'api_key_valid' not in st.session_state:
    st.session_state.api_key_valid = False
if 'available_models' not in st.session_state:
    st.session_state.available_models = []

class PDF(FPDF):
    def __init__(self):
        super().__init__()
        self.set_auto_page_break(auto=True, margin=15)
        
    def header(self):
        self.set_font('Arial', 'B', 14)
        self.set_text_color(0, 51, 102)  
        self.cell(0, 10, 'Lecture Notes - Key Points', 0, 1, 'C')
        self.set_draw_color(0, 51, 102)
        self.line(10, 25, 200, 25)
        self.ln(10)
    
    def footer(self):
        self.set_y(-15)
        self.set_font('Arial', 'I', 8)
        self.set_text_color(128, 128, 128)
        self.cell(0, 10, f'Page {self.page_no()}', 0, 0, 'C')
    
    def chapter_title(self, title):
        self.set_font('Arial', 'B', 12)
        self.set_fill_color(230, 240, 255)  
        self.set_text_color(0, 0, 0)
        self.cell(0, 8, f'  {title}', 0, 1, 'L', 1)
        self.ln(4)
    
    def chapter_body(self, text):
        self.set_font('Arial', '', 10)
        self.set_text_color(0, 0, 0)
        
        # Split text into lines and handle bullet points
        lines = text.split('\n')
        for line in lines:
            if line.strip():
                # Check if it's a bullet point
                if line.strip().startswith('-') or line.strip().startswith('•'):
                    # Add bullet point with indent
                    self.set_x(15)  # Indent
                    self.cell(5, 5, '•', 0, 0)
                    # Remove bullet character and clean the text
                    clean_text = line.strip()[1:].strip()
                    # Wrap text
                    wrapped_lines = textwrap.wrap(clean_text, width=90)
                    for i, wrapped_line in enumerate(wrapped_lines):
                        if i == 0:
                            self.set_x(20)
                            self.cell(0, 5, wrapped_line, 0, 1)
                        else:
                            self.set_x(20)
                            self.cell(0, 5, wrapped_line, 0, 1)
                
                # Check if it's a question
                elif line.strip().startswith('Q') and line[1:2].isdigit():
                    self.set_font('Arial', 'B', 10)
                    self.set_x(10)
                    self.cell(0, 5, line.strip(), 0, 1)
                    self.set_font('Arial', '', 10)
                
                # Check if it's an answer
                elif line.strip().startswith('Ans:'):
                    self.set_x(15)
                    self.cell(0, 5, line.strip(), 0, 1)
                
                # Normal text
                else:
                    # Check if it might be a heading (all caps or contains specific words)
                    if line.isupper() or any(word in line.upper() for word in ['SUMMARY', 'POINTS', 'QUESTIONS', 'DEFINITIONS', 'TIPS']):
                        self.set_font('Arial', 'B', 11)
                        self.set_x(10)
                        self.cell(0, 6, line.strip(), 0, 1)
                        self.set_font('Arial', '', 10)
                    else:
                        self.set_x(10)
                        # Wrap long text
                        wrapped_lines = textwrap.wrap(line.strip(), width=100)
                        for wrapped_line in wrapped_lines:
                            self.cell(0, 5, wrapped_line, 0, 1)
            else:
                self.ln(2)

class LectureNotesGenerator:
    def __init__(self, api_key):
        """Initialize with Gemini API"""
        try:
            genai.configure(api_key=api_key)
            
            # Pehle saare available models check karo
            models = genai.list_models()
            self.available_models = []
            
            # Sirf wo models lo jo generateContent support karte hain
            for model in models:
                if 'generateContent' in model.supported_generation_methods:
                    self.available_models.append(model.name)
            
            st.session_state.available_models = self.available_models
            
            # Priority order mein models try karo
            self.model = None
            preferred_models = [
                'models/gemini-1.5-pro',
                'models/gemini-1.5-flash',
                'models/gemini-1.0-pro',
                'models/gemini-pro',
            ]
            
            for model_name in preferred_models:
                if model_name in self.available_models:
                    try:
                        self.model = genai.GenerativeModel(model_name)
                        # Simple test
                        test_response = self.model.generate_content("test", generation_config={"max_output_tokens": 5})
                    
                        break
                    except:
                        continue
            
            # Agar koi preferred model kaam na kare to pehla available model lo
            if not self.model and self.available_models:
                first_model = self.available_models[0]
                self.model = genai.GenerativeModel(first_model)
                
            
        except Exception as e:
            st.error(f"❌ Gemini initialization error: {str(e)}")
            raise e
    
    def transcribe_audio(self, audio_bytes):
        """Convert audio to text"""
        recognizer = sr.Recognizer()
        
        # Save to temp file
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.wav')
        temp_file.write(audio_bytes)
        temp_file.close()
        
        try:
            with sr.AudioFile(temp_file.name) as source:
                recognizer.adjust_for_ambient_noise(source, duration=0.5)
                audio_data = recognizer.record(source)
                text = recognizer.recognize_google(audio_data, language="en-IN")
                return text
        except sr.UnknownValueError:
            return "❌ Audio samajh nahi aaya. Dobara try karo."
        except sr.RequestError as e:
            return f"❌ Speech recognition service error: {e}"
        except Exception as e:
            return f"❌ Transcription error: {str(e)}"
        finally:
            try:
                os.unlink(temp_file.name)
            except:
                pass
    
    def generate_notes(self, text):
        """Generate short, important study notes using Gemini"""
        
        prompt = f"""
        You are a student who just attended a lecture. Create SHORT and IMPORTANT study notes.
        
        RULES:
        - DO NOT write long paragraphs
        - DO NOT use emojis or special characters
        - Use simple bullet points with dash (-)
        - Each point should be 1 line maximum
        - Focus on what's important for exams
        
        Lecture Content:
        {text[:3000]}

        Please provide in this EXACT format:

        SUMMARY:
        [Only 5 lines - main topic covered]

        KEY POINTS:
        - [Very short point - one line]
        - [Very short point - one line]
        - [Very short point - one line]
        - [Very short point - one line]
        - [Very short point - one line]

        IMPORTANT QUESTIONS:
        Q1. [One line question]
        Ans: [One line answer]

        Q2. [One line question]
        Ans: [One line answer]

        Q3. [One line question]
        Ans: [One line answer]

        DEFINITIONS:
        - [Term] : [1 line definition]
        - [Term] : [1 line definition]
        - [Term] : [1 line definition]

        EXAM TIPS:
        - [One important tip]
        - [One important tip]
        """
        
        try:
            if not self.model:
                return "❌ NO model initialization.PLZ check API key ."
            
            # Generate content
            response = self.model.generate_content(prompt)
            
            if response and response.text:
                return response.text
            else:
                return "❌ NO response . try again."
                
        except Exception as e:
            return f"❌ Generation error: {str(e)}"

def record_audio(duration_seconds):
    """Record audio for specified duration"""
    try:
        samplerate = 44100
        
        # Recording animation
        progress_bar = st.progress(0)
        status_text = st.empty()
        time_remaining = st.empty()
        
        st.info(f"⏺️ Recording started for {duration_seconds//60} minutes {duration_seconds%60} seconds...")
        
        # Record
        recording = sd.rec(int(duration_seconds * samplerate), 
                          samplerate=samplerate, 
                          channels=1, 
                          dtype='int16')
        
        # Update progress
        for i in range(duration_seconds):
            progress_bar.progress((i + 1) / duration_seconds)
            mins_remaining = (duration_seconds - i) // 60
            secs_remaining = (duration_seconds - i) % 60
            status_text.text(f"⏺️ Recording... {i+1}/{duration_seconds} seconds")
            time_remaining.text(f"⏱️ Time left: {mins_remaining} min {secs_remaining} sec")
            sd.sleep(1000)
        
        progress_bar.empty()
        status_text.empty()
        time_remaining.empty()
        st.success(f"✅ Recording complete! ({duration_seconds//60} min {duration_seconds%60} sec)")
        
        # Save to bytes
        audio_bytes = io.BytesIO()
        sf.write(audio_bytes, recording, samplerate, format='WAV')
        audio_bytes.seek(0)
        
        return audio_bytes.getvalue()
        
    except Exception as e:
        st.error(f"Recording error: {str(e)}")
        return None

def create_pdf(content):
    """Create PDF from generated content"""
    pdf = PDF()
    pdf.add_page()
    
    # Add date
    pdf.set_font('Arial', 'I', 10)
    pdf.set_text_color(100, 100, 100)
    pdf.cell(0, 10, f'Generated on: {datetime.now().strftime("%Y-%m-%d %H:%M")}', 0, 1, 'R')
    pdf.ln(5)
    
    # Clean content - remove any special characters that might cause issues
    content = content.replace('•', '-').replace('·', '-').replace('∗', '-')
    
    # Split content into sections
    sections = content.split('\n\n')
    
    for section in sections:
        if section.strip():
            lines = section.strip().split('\n')
            
            # First line is usually the section title
            if lines:
                title = lines[0].strip()
                if ':' in title or title.isupper() or any(word in title.upper() for word in ['SUMMARY', 'POINTS', 'QUESTIONS', 'DEFINITIONS', 'TIPS']):
                    pdf.chapter_title(title)
                    
                    # Remaining lines are content
                    if len(lines) > 1:
                        content_text = '\n'.join(lines[1:])
                        pdf.chapter_body(content_text)
                else:
                    # No clear title, treat entire section as body
                    pdf.chapter_body(section)
    
    # Save to bytes
    try:
        pdf_output = pdf.output(dest='S').encode('latin-1')
    except:
        try:
            pdf_output = pdf.output(dest='S').encode('utf-8', errors='ignore')
        except:
            pdf = FPDF()
            pdf.add_page()
            pdf.set_font('Arial', '', 11)
            pdf.multi_cell(0, 5, content[:5000])  
            pdf_output = pdf.output(dest='S').encode('latin-1', errors='ignore')
    
    return pdf_output

def main():

    st.markdown("""
        <style>
        .main-header {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            padding: 20px;
            border-radius: 15px;
            color: white;
            text-align: center;
            margin-bottom: 20px;
        }
        .stButton>button {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            border: none;
            width: 100%;
            font-weight: bold;
        }
        .stButton>button:hover {
            transform: translateY(-2px);
            box-shadow: 0 4px 8px rgba(0,0,0,0.2);
        }
        .success-box {
            padding: 15px;
            background-color: #d4edda;
            border-radius: 8px;
            margin: 10px 0;
            border-left: 4px solid #28a745;
        }
        .warning-box {
            padding: 15px;
            background-color: #fff3cd;
            border-radius: 8px;
            margin: 10px 0;
            border-left: 4px solid #ffc107;
        }
        </style>
    """, unsafe_allow_html=True)
    
    # Header
    st.markdown("""
        <div class="main-header">
            <h1>🎓 Lecture Voice-to-Notes Generator</h1>
            <p>Short & Important Points</p>
        </div>
    """, unsafe_allow_html=True)
    
    # Sidebar
    with st.sidebar:
        st.header("🔑 API Configuration")
        
        # API Key input
        api_key = st.text_input(
            "Enter Gemini API Key:",
            type="password",
            help="Google AI Studio se API key lo"
        )
        
        # Test API button
        if st.button("🔄 Test API Key", use_container_width=True):
            if api_key:
                try:
                    genai.configure(api_key=api_key)
                    models = genai.list_models()
                    
                    # Filter generateContent models
                    content_models = []
                    for model in models:
                        if 'generateContent' in model.supported_generation_methods:
                            content_models.append(model.name)
                    
                    st.session_state.api_key_valid = True
                    st.session_state.available_models = content_models
                    
                    st.success(f"✅ API Key valid! {len(content_models)} models available")
                    
                    # Show first 3 models
                    with st.expander("📋 Available Models"):
                        for model in content_models[:5]:
                            st.code(model)
                            
                except Exception as e:
                    st.error(f"❌ API Key invalid: {str(e)}")
                    st.session_state.api_key_valid = False
            else:
                st.warning("⚠️ API key enter karo pehle")
        
        st.markdown("---")
        
        # Duration selector in minutes
        st.header("⏱️ Recording Duration")
        duration_minutes = st.number_input(
            "Minutes:",
            min_value=1,
            max_value=180,
            value=5,
            step=1,
            help="1 minute to 180 minutes (3 hours)"
        )
        
        if duration_minutes >= 60:
            hours = duration_minutes // 60
            mins = duration_minutes % 60
            st.info(f"⏰ Total time: {hours} hour {mins} minutes")
        else:
            st.info(f"⏰ Total time: {duration_minutes} minutes")
        
        st.markdown("---")
        st.markdown("### 📝 Instructions")
        st.markdown("""
        1. **API Key** - Enter 
        2. **Test** - check API key
        3. **Set Time** - Select the time 
        4. **Record** - Start recording
        5. **Generate** - Key points
        """)
    
    # Main content
    if not api_key:
        st.warning("👈 Please enter Gogle gemini API key in side baar")
        return
    
    if not st.session_state.api_key_valid:
        st.info("👈 Test the API key")
        return
    
    # Warning for long recordings
    if duration_minutes > 60:
        st.markdown("""
        <div class="warning-box">
            ⚠️ Long recording selected. Make sure you have enough storage space 
            and your device is plugged in.
        </div>
        """, unsafe_allow_html=True)
    
    # Main area
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("🎤 Record Lecture")
        
        # Convert minutes to seconds
        duration_seconds = duration_minutes * 60
        
        # Record button
        if st.button("🎙️ Start Recording ", use_container_width=True):
            audio_bytes = record_audio(duration_seconds)
            
            if audio_bytes:
                st.session_state.audio_bytes = audio_bytes
                st.audio(audio_bytes, format='audio/wav')
                
                # Initialize generator
                try:
                    generator = LectureNotesGenerator(api_key)
                    
                    with st.spinner("🔄 Transcribing audio... (This may take a few minutes)"):
                        text = generator.transcribe_audio(audio_bytes)
                        
                        if not text.startswith("❌"):
                            st.session_state.transcribed_text = text
                            # Show text preview
                            with st.expander("📄 View Transcribed Text"):
                                st.text(text[:500] + "..." if len(text) > 500 else text)
                            st.success("✅ Transcription successful!")
                        else:
                            st.error(text)
                            
                except Exception as e:
                    st.error(f"Error: {str(e)}")
    
    with col2:
        st.subheader("📝 Key Points")
        
        if st.session_state.transcribed_text:
            # Generate button
            if st.button("✨ Generate Key Points", use_container_width=True):
                try:
                    generator = LectureNotesGenerator(api_key)
                    
                    with st.spinner("🤖 Creating short notes..."):
                        notes = generator.generate_notes(st.session_state.transcribed_text)
                        
                        if not notes.startswith("❌"):
                            st.session_state.generated_content = notes
                            st.balloons()
                            st.success("✅ Key points generated!")
                        else:
                            st.error(notes)
                            
                except Exception as e:
                    st.error(f"Error: {str(e)}")
        
        # Show generated content
        if st.session_state.generated_content:
            with st.expander("📚 Key Points", expanded=True):
                st.markdown(st.session_state.generated_content)
            
            st.markdown("---")
            st.markdown("### 📥 Download Options")
            
            # Download buttons
            col_d1, col_d2 = st.columns(2)
            
            with col_d1:
                # Text download
                st.download_button(
                    label="📥 Download as Text",
                    data=st.session_state.generated_content,
                    file_name=f"key_points_{datetime.now().strftime('%Y%m%d_%H%M')}.txt",
                    mime="text/plain",
                    use_container_width=True
                )
            
            with col_d2:
                # PDF download
                if st.button("📥 Generate PDF", use_container_width=True):
                    with st.spinner("Creating PDF... (This may take a moment)"):
                        try:
                            pdf_bytes = create_pdf(st.session_state.generated_content)
                            
                            st.download_button(
                                label="📥 Click to Download PDF",
                                data=pdf_bytes,
                                file_name=f"Key_points.pdf",
                                mime="application/pdf",
                                use_container_width=True
                            )
                            st.success("✅ PDF created successfully!")
                        except Exception as e:
                            st.error(f"PDF creation error: {str(e)}")
                            # Fallback to text download
                            st.info("Falling back to text download...")
                            st.download_button(
                                label="📥 Download as Text (Alternative)",
                                data=st.session_state.generated_content,
                                file_name=f"Key_points.txt",
                                mime="text/plain",
                                use_container_width=True
                            )

if __name__ == "__main__":
    main()