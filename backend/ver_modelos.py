import google.generativeai as genai
import os
from dotenv import load_dotenv

# Carrega a chave
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))
api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    print("❌ Erro: Não achei a GEMINI_API_KEY no .env")
else:
    genai.configure(api_key=api_key)
    
    print(f"🔑 Chave configurada. Listando modelos disponíveis...")
    print("-" * 40)
    
    try:
        for m in genai.list_models():
            # Filtra apenas modelos que geram texto (chat)
            if 'generateContent' in m.supported_generation_methods:
                print(f"✅ {m.name}")
    except Exception as e:
        print(f"❌ Erro ao conectar no Google: {e}")