import requests

# Configurações do seu Waha
URL = URL = "http://localhost:3000/api/default/groups"
HEADERS = {"X-Api-Key": "123456"} # A chave que definimos no docker-compose

print("🔍 Buscando grupos no seu WhatsApp...")

try:
    response = requests.get(URL, headers=HEADERS)
    
    if response.status_code == 200:
        grupos = response.json()
        print(f"\n✅ Encontrei {len(grupos)} grupos:\n")
        
        for g in grupos:
            nome = g.get('name', 'Sem Nome')
            id_grupo = g.get('id', 'Sem ID') # Às vezes o ID vem dentro de um objeto '_serialized' dependendo da versão
            
            # Ajuste para pegar o ID correto (string)
            if isinstance(id_grupo, dict):
                id_str = id_grupo.get('_serialized')
            else:
                id_str = id_grupo
            
            print(f"📂 Nome: {nome}")
            print(f"🆔 ID:   {id_str}")
            print("-" * 40)
            
        print("\n👉 Copie o ID do grupo que você quer usar.")
    else:
        print(f"❌ Erro {response.status_code}: {response.text}")

except Exception as e:
    print(f"❌ Erro de conexão: {e}")