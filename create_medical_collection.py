import os
from dotenv import load_dotenv

import weaviate
from weaviate.classes.init import Auth
from weaviate.classes.config import Configure, Property, DataType

load_dotenv()

COLLECTION_NAME = "MedicalKnowledge"

client = weaviate.connect_to_weaviate_cloud(
    cluster_url=os.environ["WEAVIATE_URL"],
    auth_credentials=Auth.api_key(os.environ["WEAVIATE_API_KEY"]),
    headers={
        "X-Cohere-Api-Key": os.environ["COHERE_APIKEY"],
    },
)

try:
    # Free Sandbox clusters allow only 1 collection at a time. Clear out
    # any leftover collections from other exercises before creating this one.
    for existing_name in list(client.collections.list_all()):
        print(f"Deleting existing collection: {existing_name}")
        client.collections.delete(existing_name)

    collection = client.collections.create(
        name=COLLECTION_NAME,
        properties=[
            Property(name="topic", data_type=DataType.TEXT),
            Property(name="content", data_type=DataType.TEXT),
            Property(name="category", data_type=DataType.TEXT),
        ],
        vector_config=Configure.Vectors.text2vec_cohere(),
    )

    print(f"✅ '{COLLECTION_NAME}' collection created.")

    # Starter set of general health topics. Weaviate will call Cohere to
    # embed each one automatically as it's inserted.
    documents = [
        {
            "topic": "Headache — general information",
            "category": "headache",
            "content": (
                "Headaches are commonly caused by tension (stress, poor posture, eye strain), "
                "dehydration, lack of sleep, or migraines. Tension headaches usually feel like "
                "a tight band around the head. Migraines are often one-sided, throbbing, and may "
                "come with nausea or sensitivity to light. Mild headaches often respond to rest, "
                "hydration, and over-the-counter pain relief used as directed. Seek urgent care for "
                "a sudden, severe 'worst headache of your life,' a headache after a head injury, or "
                "one accompanied by confusion, vision changes, weakness, or stiff neck with fever."
            ),
        },
        {
            "topic": "Fever — general information",
            "category": "fever",
            "content": (
                "A fever is usually a sign the body is fighting an infection. For adults, a temperature "
                "up to about 102°F (38.9°C) with mild symptoms can often be managed at home with rest, "
                "fluids, and fever reducers as directed. Seek medical care for a fever above 103°F "
                "(39.4°C), a fever lasting more than three days, or if it's accompanied by a stiff neck, "
                "rash, difficulty breathing, confusion, or persistent vomiting."
            ),
        },
        {
            "topic": "Sore throat — general information",
            "category": "sore throat",
            "content": (
                "Most sore throats are caused by viral infections (like a cold) and improve within a "
                "week with rest, fluids, and warm salt-water gargles. Strep throat (bacterial) often "
                "causes severe pain without a cough, along with fever and swollen glands, and needs a "
                "clinician's evaluation since it may require antibiotics. Seek care promptly for "
                "difficulty swallowing, drooling, difficulty breathing, or a sore throat lasting more "
                "than a week."
            ),
        },
        {
            "topic": "Stomach ache / abdominal pain — general information",
            "category": "stomach pain",
            "content": (
                "Mild stomach pain is often caused by indigestion, gas, constipation, or a stomach bug, "
                "and often improves with rest, hydration, and bland foods. Seek urgent medical attention "
                "for severe or worsening pain, pain localized to the lower right abdomen (possible "
                "appendicitis), pain with a hard/rigid abdomen, persistent vomiting, blood in stool or "
                "vomit, or pain following an injury."
            ),
        },
        {
            "topic": "Cough — general information",
            "category": "cough",
            "content": (
                "Coughs are frequently caused by colds, allergies, or irritants, and usually resolve "
                "within one to two weeks with rest, fluids, and honey or lozenges for soothing. A "
                "persistent cough lasting more than three weeks, one that produces blood, or one "
                "accompanied by chest pain, high fever, or shortness of breath warrants medical "
                "evaluation."
            ),
        },
        {
            "topic": "Fatigue — general information",
            "category": "fatigue",
            "content": (
                "Everyday fatigue is often linked to poor sleep, stress, dehydration, or overexertion, "
                "and typically improves with rest and better sleep habits. Persistent fatigue lasting "
                "weeks, or fatigue accompanied by unexplained weight loss, shortness of breath, chest "
                "pain, or significant mood changes, should be evaluated by a healthcare provider, as it "
                "can sometimes signal an underlying condition."
            ),
        },
    ]

    result = collection.data.insert_many(documents)

    if result.has_errors:
        print("Some documents failed to insert:")
        print(result.errors)
    else:
        print(f"✅ Inserted {len(documents)} health topics into '{COLLECTION_NAME}'.")

finally:
    client.close()