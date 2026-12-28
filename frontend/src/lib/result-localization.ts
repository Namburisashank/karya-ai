import type { Language, WorkflowAction } from "@/lib/types";

type LocalizedMessage = Record<Language, string>;

const messages: Record<string, LocalizedMessage> = {
  generate_document: {
    "en-IN": "Document generated successfully.",
    "te-IN": "మీ డాక్యుమెంట్ విజయవంతంగా రూపొందించబడింది.",
    "hi-IN": "आपका दस्तावेज़ सफलतापूर्वक तैयार हो गया है।",
  },

  prepare_email: {
    "en-IN": "Email prepared. It has not been sent.",
    "te-IN": "ఈమెయిల్ సిద్ధం చేయబడింది. ఇంకా పంపబడలేదు.",
    "hi-IN": "ईमेल तैयार हो गया है। अभी भेजा नहीं गया है।",
  },

  create_gmail_draft: {
    "en-IN": "Gmail draft created successfully. The email has not been sent.",
    "te-IN": "జీమెయిల్ డ్రాఫ్ట్ విజయవంతంగా రూపొందించబడింది. ఈమెయిల్ ఇంకా పంపబడలేదు.",
    "hi-IN": "जीमेल ड्राफ्ट सफलतापूर्वक तैयार हो गया है। ईमेल अभी भेजा नहीं गया है।",
  },

  send_email: {
    "en-IN": "Email sent successfully.",
    "te-IN": "ఈమెయిల్ విజయవంతంగా పంపబడింది.",
    "hi-IN": "ईमेल सफलतापूर्वक भेज दिया गया है।",
  },

  create_calendar_event: {
    "en-IN": "Calendar event created successfully.",
    "te-IN": "క్యాలెండర్ ఈవెంట్ విజయవంతంగా రూపొందించబడింది.",
    "hi-IN": "कैलेंडर इवेंट सफलतापूर्वक बना दिया गया है।",
  },

  generate_calendar_file: {
    "en-IN": "Calendar file generated successfully.",
    "te-IN": "క్యాలెండర్ ఫైల్ విజయవంతంగా రూపొందించబడింది.",
    "hi-IN": "कैलेंडर फ़ाइल सफलतापूर्वक तैयार हो गई है।",
  },
};

const calendarAvailable: LocalizedMessage = {
  "en-IN": "Your calendar is free during the requested time.",
  "te-IN": "మీరు కోరిన సమయంలో మీ క్యాలెండర్ ఖాళీగా ఉంది.",
  "hi-IN": "आपका कैलेंडर अनुरोधित समय पर खाली है।",
};

const calendarBusy: LocalizedMessage = {
  "en-IN": "Your calendar has a scheduling conflict.",
  "te-IN": "మీరు కోరిన సమయంలో క్యాలెండర్‌లో ఇతర కార్యక్రమాలు ఉన్నాయి.",
  "hi-IN": "अनुरोधित समय पर आपके कैलेंडर में अन्य कार्यक्रम हैं।",
};

const completed: LocalizedMessage = {
  "en-IN": "Action completed successfully.",
  "te-IN": "పని విజయవంతంగా పూర్తయింది.",
  "hi-IN": "कार्य सफलतापूर्वक पूरा हो गया है।",
};

export function localizeResult(
  action: WorkflowAction,
  language: Language
): string {
  const original = action.result?.message ?? "";

  if (
    language === "en-IN" ||
    action.status !== "completed" ||
    action.result?.success !== true
  ) {
    return original;
  }

  if (action.action_type === "check_calendar_availability") {
    const available = action.result.data?.available;

    if (available === true) {
      return calendarAvailable[language];
    }

    if (available === false) {
      return calendarBusy[language];
    }

    return completed[language];
  }

  return (
    messages[action.action_type]?.[language] ??
    completed[language]
  );
}

export const voiceLabels: Record<
  Language,
  { listen: string; generating: string }
> = {
  "en-IN": {
    listen: "Listen to result",
    generating: "Generating speech...",
  },
  "te-IN": {
    listen: "ఫలితాన్ని వినండి",
    generating: "ఆడియో సిద్ధం అవుతోంది...",
  },
  "hi-IN": {
    listen: "परिणाम सुनें",
    generating: "ऑडियो तैयार हो रहा है...",
  },
};
