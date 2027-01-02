/* KARMIQ Telugu & English Voice Assistant
 * Uses Web Speech API (SpeechRecognition) when supported by the browser and
 * SpeechSynthesis for spoken replies. Zero audio recordings are uploaded or stored.
 */
(function () {
    'use strict';

    const UI_STRINGS = {
        'en-IN': {
            title: 'Voice Assistant',
            startMic: 'Start Speaking',
            stopMic: 'Stop Listening',
            stopAudio: 'Stop Audio',
            listening: 'Listening in English... speak now.',
            processing: 'Interpreting command...',
            inputLabel: 'Recognized text (edit anytime or type below)',
            placeholder: 'e.g. "Find an electrician near me" or "Show my active projects"',
            submit: 'Submit Command',
            clear: 'Clear',
            replyHeader: 'Assistant Reply',
            replay: 'Speak',
            confirmTitle: 'Please Confirm Details',
            confirmCancel: 'Edit / Cancel',
            examplesLabel: 'Try saying or clicking:',
            noStt: 'Your browser does not support voice recognition (Web Speech API). Use the text box below as a fallback. Chrome or Edge is recommended.',
            sttLangUnsupported: 'Your browser does not support English speech recognition. Please type your command below.',
            sttDenied: 'Microphone permission was denied. Allow microphone access or type your command below.',
            sttNoSpeech: 'No speech was detected. Please try again or type your command below.',
            sttNetwork: 'Speech recognition requires an active internet connection in this browser. You can type your command below.',
            sttAudioCapture: 'No working microphone was detected. Please type your command below.',
            sttGeneric: 'Voice input stopped unexpectedly. Please try again or type your command below.',
            noTts: 'Text-to-speech is not supported in this browser. You can still read every reply above.',
            noVoiceForLang: 'No English voice is installed on this browser/device for audio playback. You can still read the reply above.',
            networkError: 'Could not reach the server. Please check your connection and try again.',
            professionLabel: 'Service',
            cityLabel: 'City',
            descLabel: 'Description',
            defaultExamples: [
                'Find an electrician near me',
                'Show my quotations',
                'Show my active projects',
                'Help',
            ],
        },
        'te-IN': {
            title: 'వాయిస్ అసిస్టెంట్',
            startMic: 'మాట్లాడండి',
            stopMic: 'ఆపండి',
            stopAudio: 'ఆడియో ఆపండి',
            listening: 'తెలుగులో వింటున్నాను... ఇప్పుడు మాట్లాడండి.',
            processing: 'కమాండ్ పరిశీలిస్తున్నాను...',
            inputLabel: 'గుర్తించిన టెక్స్ట్ (అవసరమైతే మార్చండి లేదా టైప్ చేయండి)',
            placeholder: 'ఉదా: "నాకు ఒక ప్లంబర్ కావాలి" లేదా "నా quotation చూపించు"',
            submit: 'పంపండి',
            clear: 'క్లియర్',
            replyHeader: 'అసిస్టెంట్ సమాధానం',
            replay: 'వినండి',
            confirmTitle: 'దయచేసి వివరాలను నిర్ధారించండి',
            confirmCancel: 'మార్చు / రద్దు చేయి',
            examplesLabel: 'ఇలా చెప్పండి లేదా క్లిక్ చేయండి:',
            noStt: 'మీ బ్రౌజర్ వాయిస్ రికగ్నిషన్ (Web Speech API) ను సపోర్ట్ చేయదు. దయచేసి క్రింది టెక్స్ట్ బాక్స్ ఉపయోగించండి. Chrome లేదా Edge సిఫార్సు చేయబడింది.',
            sttLangUnsupported: 'ఈ బ్రౌజర్ తెలుగు స్పీచ్ రికగ్నిషన్‌ను సపోర్ట్ చేయదు. దయచేసి క్రింది బాక్స్‌లో టైప్ చేయండి.',
            sttDenied: 'మైక్రోఫోన్ అనుమతి నిరాకరించబడింది. అనుమతి ఇవ్వండి లేదా క్రింద టైప్ చేయండి.',
            sttNoSpeech: 'మీ మాట వినపడలేదు. మళ్లీ ప్రయత్నించండి లేదా టైప్ చేయండి.',
            sttNetwork: 'స్పీచ్ రికగ్నిషన్ కోసం ఇంటర్నెట్ కనెక్షన్ అవసరం. మీరు క్రింద టైప్ చేయవచ్చు.',
            sttAudioCapture: 'మైక్రోఫోన్ కనిపించలేదు. దయచేసి క్రింద టైప్ చేయండి.',
            sttGeneric: 'వాయిస్ ఇన్‌పుట్ ఆగిపోయింది. మళ్లీ ప్రయత్నించండి లేదా టైప్ చేయండి.',
            noTts: 'ఈ బ్రౌజర్ టెక్స్ట్-టు-స్పీచ్‌ను సపోర్ట్ చేయదు. సమాధానాన్ని మీరు పైన చదవవచ్చు.',
            noVoiceForLang: 'ఈ బ్రౌజర్/డివైస్‌లో తెలుగు వాయిస్ అందుబాటులో లేదు. అయినా మీరు తెలుగు సమాధానాన్ని పైన చదవవచ్చు.',
            networkError: 'సర్వర్‌ను సంప్రదించలేకపోయాము. దయచేసి మళ్లీ ప్రయత్నించండి.',
            professionLabel: 'సేవ',
            cityLabel: 'నగరం',
            descLabel: 'వివరణ',
            defaultExamples: [
                'నాకు ఒక ప్లంబర్ కావాలి',
                'నాకు పెయింటర్ కావాలి',
                'నా quotation చూపించు',
                'నా ప్రాజెక్టులు చూపించు',
            ],
        },
    };

    document.addEventListener('DOMContentLoaded', () => {
        const root = document.getElementById('karmiqVoiceAssistant');
        if (!root) return;

        const interpretUrl = root.dataset.interpretUrl;
        const toggleBtn = document.getElementById('voiceWidgetToggle');
        const closeBtn = document.getElementById('voiceWidgetClose');
        const panel = document.getElementById('voiceWidgetPanel');
        const langSelect = document.getElementById('voiceLanguageSelect');
        const supportNotice = document.getElementById('voiceSupportNotice');
        const micStartBtn = document.getElementById('voiceMicStartBtn');
        const micStopBtn = document.getElementById('voiceMicStopBtn');
        const stopSpeakBtn = document.getElementById('voiceStopSpeakBtn');
        const statusBar = document.getElementById('voiceStatusBar');
        const statusText = document.getElementById('voiceStatusText');
        const form = document.getElementById('voiceCommandForm');
        const input = document.getElementById('voiceCommandInput');
        const clearBtn = document.getElementById('voiceClearBtn');
        const submitBtn = document.getElementById('voiceSubmitBtn');
        const responseCard = document.getElementById('voiceResponseCard');
        const replyText = document.getElementById('voiceReplyText');
        const summaryRow = document.getElementById('voiceSummaryRow');
        const confirmBox = document.getElementById('voiceConfirmBox');
        const confirmTitle = document.getElementById('voiceConfirmTitle');
        const confirmDetails = document.getElementById('voiceConfirmDetails');
        const confirmProceedBtn = document.getElementById('voiceConfirmProceedBtn');
        const confirmCancelBtn = document.getElementById('voiceConfirmCancelBtn');
        const actionLink = document.getElementById('voiceActionLink');
        const replayBtn = document.getElementById('voiceReplayBtn');
        const ttsNotice = document.getElementById('voiceTtsNotice');
        const suggestionsWrap = document.getElementById('voiceSuggestions');

        const SpeechRecognitionCtor = window.SpeechRecognition || window.webkitSpeechRecognition || null;
        const hasSpeechSynthesis = 'speechSynthesis' in window && typeof window.SpeechSynthesisUtterance === 'function';

        let currentLang = localStorage.getItem('karmiq_voice_lang') || 'en-IN';
        if (currentLang !== 'en-IN' && currentLang !== 'te-IN') {
            currentLang = 'en-IN';
        }
        langSelect.value = currentLang;

        let recognition = null;
        let isListening = false;
        let lastSpeakText = '';

        const getStrings = () => UI_STRINGS[currentLang] || UI_STRINGS['en-IN'];

        const getCsrfToken = () => {
            const inputToken = form.querySelector('input[name="csrfmiddlewaretoken"]');
            if (inputToken && inputToken.value) return inputToken.value;
            const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
            return match ? decodeURIComponent(match[1]) : '';
        };

        const showNotice = (msg, level = 'warning') => {
            if (!msg) {
                supportNotice.hidden = true;
                supportNotice.textContent = '';
                return;
            }
            supportNotice.className = `alert alert-${level} karmiq-alert small py-2 px-3 mb-3`;
            supportNotice.textContent = msg;
            supportNotice.hidden = false;
        };

        const setStatus = (msg, mode = 'listening') => {
            if (!msg) {
                statusBar.hidden = true;
                statusBar.classList.remove('is-processing');
                return;
            }
            statusText.textContent = msg;
            statusBar.classList.toggle('is-processing', mode === 'processing');
            statusBar.hidden = false;
        };

        const renderSuggestions = (items) => {
            const list = Array.isArray(items) && items.length ? items : getStrings().defaultExamples;
            suggestionsWrap.innerHTML = '';
            list.forEach((phrase) => {
                const chip = document.createElement('button');
                chip.type = 'button';
                chip.className = 'voice-suggestion-chip';
                chip.textContent = phrase;
                chip.addEventListener('click', () => {
                    input.value = phrase;
                    input.focus();
                    submitCommand(phrase);
                });
                suggestionsWrap.appendChild(chip);
            });
        };

        const updateLanguageUI = () => {
            const s = getStrings();
            document.getElementById('voicePanelTitle').textContent = s.title;
            micStartBtn.innerHTML = `<i class="bi bi-mic-fill me-1"></i>${s.startMic}`;
            micStopBtn.innerHTML = `<i class="bi bi-stop-circle-fill me-1"></i>${s.stopMic}`;
            stopSpeakBtn.innerHTML = `<i class="bi bi-volume-mute-fill me-1"></i>${s.stopAudio}`;
            document.getElementById('voiceInputLabel').textContent = s.inputLabel;
            input.placeholder = s.placeholder;
            submitBtn.innerHTML = `<i class="bi bi-send me-1"></i>${s.submit}`;
            clearBtn.textContent = s.clear;
            document.getElementById('voiceResponseHeader').innerHTML = `<i class="bi bi-chat-dots text-primary me-1"></i>${s.replyHeader}`;
            replayBtn.innerHTML = `<i class="bi bi-volume-up me-1"></i>${s.replay}`;
            confirmTitle.innerHTML = `<i class="bi bi-shield-check text-primary me-1"></i>${s.confirmTitle}`;
            confirmCancelBtn.textContent = s.confirmCancel;
            document.getElementById('voiceExamplesLabel').textContent = s.examplesLabel;

            if (!SpeechRecognitionCtor) {
                micStartBtn.disabled = true;
                showNotice(s.noStt, 'warning');
            } else {
                micStartBtn.disabled = false;
                showNotice('');
            }
            renderSuggestions();
        };

        const stopSpeaking = () => {
            if (hasSpeechSynthesis) {
                window.speechSynthesis.cancel();
            }
            stopSpeakBtn.hidden = true;
        };

        const pickVoice = (lang) => {
            if (!hasSpeechSynthesis) return null;
            const voices = window.speechSynthesis.getVoices() || [];
            const prefix = lang.slice(0, 2).toLowerCase();
            return (
                voices.find((v) => v.lang && v.lang.toLowerCase() === lang.toLowerCase()) ||
                voices.find((v) => v.lang && v.lang.toLowerCase().startsWith(prefix)) ||
                null
            );
        };

        const speakText = (text, lang) => {
            const s = getStrings();
            ttsNotice.hidden = true;
            ttsNotice.textContent = '';

            if (!text) return;
            if (!hasSpeechSynthesis) {
                ttsNotice.textContent = s.noTts;
                ttsNotice.hidden = false;
                return;
            }

            window.speechSynthesis.cancel();
            const voice = pickVoice(lang);
            if (!voice && lang === 'te-IN') {
                // Be honest when Telugu TTS voice isn't installed on the OS/browser.
                ttsNotice.textContent = s.noVoiceForLang;
                ttsNotice.hidden = false;
                stopSpeakBtn.hidden = true;
                return;
            }

            const utterance = new window.SpeechSynthesisUtterance(text);
            utterance.lang = lang;
            if (voice) utterance.voice = voice;
            utterance.onstart = () => {
                stopSpeakBtn.hidden = false;
            };
            utterance.onend = () => {
                stopSpeakBtn.hidden = true;
            };
            utterance.onerror = () => {
                stopSpeakBtn.hidden = true;
                if (!voice) {
                    ttsNotice.textContent = s.noVoiceForLang;
                    ttsNotice.hidden = false;
                }
            };
            window.speechSynthesis.speak(utterance);
        };

        const stopListening = () => {
            if (recognition && isListening) {
                try {
                    recognition.stop();
                } catch (_) {
                    // Ignore stop errors if already ended.
                }
            }
            isListening = false;
            micStartBtn.hidden = false;
            micStopBtn.hidden = true;
            setStatus('');
        };

        const startListening = () => {
            const s = getStrings();
            if (!SpeechRecognitionCtor) {
                showNotice(s.noStt, 'warning');
                return;
            }
            stopSpeaking();
            showNotice('');

            recognition = new SpeechRecognitionCtor();
            recognition.lang = currentLang;
            recognition.interimResults = true;
            recognition.continuous = false;
            recognition.maxAlternatives = 1;

            let finalTranscript = '';

            recognition.onstart = () => {
                isListening = true;
                micStartBtn.hidden = true;
                micStopBtn.hidden = false;
                setStatus(s.listening, 'listening');
            };

            recognition.onresult = (event) => {
                let interim = '';
                for (let i = event.resultIndex; i < event.results.length; i += 1) {
                    const chunk = event.results[i][0].transcript;
                    if (event.results[i].isFinal) {
                        finalTranscript += chunk;
                    } else {
                        interim += chunk;
                    }
                }
                input.value = (finalTranscript + ' ' + interim).trim();
            };

            recognition.onerror = (event) => {
                const err = event.error || '';
                let message = s.sttGeneric;
                if (err === 'language-not-supported') message = s.sttLangUnsupported;
                else if (err === 'not-allowed' || err === 'service-not-allowed') message = s.sttDenied;
                else if (err === 'no-speech') message = s.sttNoSpeech;
                else if (err === 'network') message = s.sttNetwork;
                else if (err === 'audio-capture') message = s.sttAudioCapture;
                showNotice(message, 'warning');
                stopListening();
            };

            recognition.onend = () => {
                stopListening();
                // Put focus in the editable text box so the user can review/edit before submitting.
                if (input.value.trim()) {
                    input.focus();
                }
            };

            try {
                recognition.start();
            } catch (_) {
                showNotice(s.sttGeneric, 'warning');
                stopListening();
            }
        };

        const renderResponse = (data) => {
            const s = getStrings();
            responseCard.hidden = false;
            replyText.textContent = data.reply_text || '';
            responseCard.classList.toggle('is-blocked', Boolean(data.is_blocked));
            lastSpeakText = data.speak_text || data.reply_text || '';

            // Summary metrics
            summaryRow.innerHTML = '';
            if (Array.isArray(data.summary_items) && data.summary_items.length) {
                data.summary_items.forEach((item) => {
                    const pill = document.createElement('span');
                    pill.className = 'voice-metric-pill';
                    const strong = document.createElement('strong');
                    strong.textContent = String(Number(item.value));
                    pill.appendChild(strong);
                    pill.appendChild(document.createTextNode(' ' + (item.label || '')));
                    summaryRow.appendChild(pill);
                });
                summaryRow.hidden = false;
            } else {
                summaryRow.hidden = true;
            }

            // Confirmation preview for Create Service Request
            if (data.requires_confirmation && data.extracted && data.action_url) {
                confirmDetails.innerHTML = '';
                const rows = [
                    [s.professionLabel, data.extracted.profession_label],
                    [s.cityLabel, data.extracted.city],
                    [s.descLabel, data.extracted.description],
                ];
                rows.forEach(([label, val]) => {
                    const dt = document.createElement('dt');
                    dt.textContent = label;
                    const dd = document.createElement('dd');
                    dd.textContent = val || '—';
                    confirmDetails.appendChild(dt);
                    confirmDetails.appendChild(dd);
                });
                confirmProceedBtn.href = data.action_url;
                confirmProceedBtn.textContent = data.action_label || 'Confirm & Open Request Form';
                confirmBox.hidden = false;
                actionLink.hidden = true;
            } else {
                confirmBox.hidden = true;
                if (data.action_url && data.action_label) {
                    actionLink.href = data.action_url;
                    actionLink.textContent = data.action_label;
                    actionLink.hidden = false;
                } else {
                    actionLink.hidden = true;
                }
            }

            if (Array.isArray(data.suggestions)) {
                renderSuggestions(data.suggestions);
            }

            speakText(lastSpeakText, data.language || currentLang);
        };

        const submitCommand = async (rawText) => {
            const s = getStrings();
            const text = (rawText !== undefined ? rawText : input.value).trim();
            if (!text) {
                input.focus();
                showNotice(
                    currentLang === 'te-IN'
                        ? 'దయచేసి ఒక కమాండ్ చెప్పండి లేదా టైప్ చేయండి.'
                        : 'Please speak or type a command first.',
                    'warning'
                );
                return;
            }

            stopListening();
            showNotice('');
            setStatus(s.processing, 'processing');
            submitBtn.disabled = true;

            try {
                const res = await fetch(interpretUrl, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': getCsrfToken(),
                    },
                    body: JSON.stringify({
                        text,
                        language: currentLang,
                    }),
                });
                const data = await res.json();
                renderResponse(data);
            } catch (_) {
                showNotice(s.networkError, 'danger');
            } finally {
                setStatus('');
                submitBtn.disabled = false;
            }
        };

        // Event bindings
        const setPanelOpen = (open) => {
            panel.hidden = !open;
            toggleBtn.setAttribute('aria-expanded', String(open));
            if (open) {
                input.focus();
            } else {
                stopListening();
                stopSpeaking();
            }
        };

        toggleBtn.addEventListener('click', () => setPanelOpen(panel.hidden));
        closeBtn.addEventListener('click', () => setPanelOpen(false));
        micStartBtn.addEventListener('click', startListening);
        micStopBtn.addEventListener('click', stopListening);
        stopSpeakBtn.addEventListener('click', stopSpeaking);
        replayBtn.addEventListener('click', () => speakText(lastSpeakText, currentLang));
        confirmCancelBtn.addEventListener('click', () => {
            confirmBox.hidden = true;
            input.focus();
        });
        clearBtn.addEventListener('click', () => {
            input.value = '';
            responseCard.hidden = true;
            showNotice(SpeechRecognitionCtor ? '' : getStrings().noStt, 'warning');
            input.focus();
        });
        langSelect.addEventListener('change', () => {
            stopListening();
            stopSpeaking();
            currentLang = langSelect.value;
            localStorage.setItem('karmiq_voice_lang', currentLang);
            responseCard.hidden = true;
            updateLanguageUI();
        });
        form.addEventListener('submit', (e) => {
            e.preventDefault();
            submitCommand();
        });

        // Escape key closes panel cleanly
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && !panel.hidden) {
                setPanelOpen(false);
            }
        });

        updateLanguageUI();
    });
})();
